using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using FoodWiseAi.Api.Models;
using Microsoft.Extensions.Options;
using MimeKit;

namespace FoodWiseAi.Api.Services;

/// <summary>
/// Gửi email bằng Gmail API qua HTTPS (cổng 443) — dùng được trên Render free (SMTP bị chặn), gửi tới bất kỳ ai.
/// Biến môi trường: GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, GMAIL_REFRESH_TOKEN (cấp quyền gmail.send),
/// GMAIL_SENDER (hoặc SMTP_SENDER_EMAIL) = địa chỉ Gmail đã cấp quyền.
/// </summary>
public sealed class GmailApiEmailSender : IEmailSender
{
    private static readonly SemaphoreSlim TokenLock = new(1, 1);
    private static string? _accessToken;
    private static DateTime _accessTokenExpiry = DateTime.MinValue;

    private readonly HttpClient _http;
    private readonly SmtpSettings _settings;
    private readonly ILogger<GmailApiEmailSender> _logger;

    public GmailApiEmailSender(HttpClient http, IOptions<SmtpSettings> options, ILogger<GmailApiEmailSender> logger)
    {
        _http = http;
        _settings = options.Value;
        _logger = logger;
        _http.Timeout = TimeSpan.FromSeconds(20);
    }

    public async Task SendAsync(string toEmail, string subject, string htmlBody, string textBody)
    {
        var sender = Environment.GetEnvironmentVariable("GMAIL_SENDER");
        if (string.IsNullOrWhiteSpace(sender)) sender = _settings.SenderEmail;
        if (string.IsNullOrWhiteSpace(sender)) sender = _settings.UserName;
        if (string.IsNullOrWhiteSpace(sender))
        {
            throw new InvalidOperationException("Thiếu GMAIL_SENDER (hoặc SMTP_SENDER_EMAIL).");
        }

        var message = new MimeMessage();
        message.From.Add(new MailboxAddress(_settings.SenderName, sender));
        message.To.Add(MailboxAddress.Parse(toEmail));
        message.Subject = subject;
        message.Body = new BodyBuilder { HtmlBody = htmlBody, TextBody = textBody }.ToMessageBody();

        using var ms = new MemoryStream();
        await message.WriteToAsync(ms);
        var raw = Convert.ToBase64String(ms.ToArray()).Replace('+', '-').Replace('/', '_').TrimEnd('=');

        var token = await GetAccessTokenAsync();
        using var request = new HttpRequestMessage(HttpMethod.Post, "https://gmail.googleapis.com/gmail/v1/users/me/messages/send");
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
        request.Content = JsonContent.Create(new { raw });

        using var response = await _http.SendAsync(request);
        if (!response.IsSuccessStatusCode)
        {
            var detail = await response.Content.ReadAsStringAsync();
            _logger.LogError("Gmail API trả về {Status}: {Detail}", (int)response.StatusCode, detail);
            throw new InvalidOperationException($"Gmail API lỗi {(int)response.StatusCode}");
        }
    }

    private async Task<string> GetAccessTokenAsync()
    {
        if (_accessToken != null && DateTime.UtcNow < _accessTokenExpiry) return _accessToken;

        await TokenLock.WaitAsync();
        try
        {
            if (_accessToken != null && DateTime.UtcNow < _accessTokenExpiry) return _accessToken;

            var form = new FormUrlEncodedContent(new Dictionary<string, string>
            {
                ["client_id"] = Environment.GetEnvironmentVariable("GMAIL_CLIENT_ID") ?? "",
                ["client_secret"] = Environment.GetEnvironmentVariable("GMAIL_CLIENT_SECRET") ?? "",
                ["refresh_token"] = Environment.GetEnvironmentVariable("GMAIL_REFRESH_TOKEN") ?? "",
                ["grant_type"] = "refresh_token"
            });
            using var response = await _http.PostAsync("https://oauth2.googleapis.com/token", form);
            var payload = await response.Content.ReadAsStringAsync();
            if (!response.IsSuccessStatusCode)
            {
                _logger.LogError("Làm mới token Gmail thất bại {Status}: {Detail}", (int)response.StatusCode, payload);
                throw new InvalidOperationException($"Không lấy được access token Gmail ({(int)response.StatusCode})");
            }

            using var doc = JsonDocument.Parse(payload);
            _accessToken = doc.RootElement.GetProperty("access_token").GetString();
            var expires = doc.RootElement.TryGetProperty("expires_in", out var e) ? e.GetInt32() : 3600;
            _accessTokenExpiry = DateTime.UtcNow.AddSeconds(expires - 120);
            return _accessToken!;
        }
        finally
        {
            TokenLock.Release();
        }
    }
}
