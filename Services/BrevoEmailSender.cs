using System.Net.Http.Json;
using FoodWiseAi.Api.Models;
using Microsoft.Extensions.Options;

namespace FoodWiseAi.Api.Services;

/// <summary>
/// Gửi email qua Brevo (HTTPS API, cổng 443). Dùng khi môi trường chặn cổng SMTP (ví dụ Render free).
/// Cần biến môi trường BREVO_API_KEY và SMTP_SENDER_EMAIL (địa chỉ đã xác minh trong Brevo).
/// </summary>
public sealed class BrevoEmailSender : IEmailSender
{
    private readonly HttpClient _http;
    private readonly SmtpSettings _settings;
    private readonly ILogger<BrevoEmailSender> _logger;

    public BrevoEmailSender(HttpClient http, IOptions<SmtpSettings> options, ILogger<BrevoEmailSender> logger)
    {
        _http = http;
        _settings = options.Value;
        _logger = logger;
        _http.Timeout = TimeSpan.FromSeconds(20);
    }

    public async Task SendAsync(string toEmail, string subject, string htmlBody, string textBody)
    {
        var apiKey = Environment.GetEnvironmentVariable("BREVO_API_KEY");
        var sender = string.IsNullOrWhiteSpace(_settings.SenderEmail) ? _settings.UserName : _settings.SenderEmail;
        if (string.IsNullOrWhiteSpace(apiKey) || string.IsNullOrWhiteSpace(sender))
        {
            throw new InvalidOperationException("Thiếu BREVO_API_KEY hoặc SMTP_SENDER_EMAIL.");
        }

        using var request = new HttpRequestMessage(HttpMethod.Post, "https://api.brevo.com/v3/smtp/email");
        request.Headers.Add("api-key", apiKey);
        request.Content = JsonContent.Create(new
        {
            sender = new { name = _settings.SenderName, email = sender },
            to = new[] { new { email = toEmail } },
            subject,
            htmlContent = htmlBody,
            textContent = textBody
        });

        using var response = await _http.SendAsync(request);
        if (!response.IsSuccessStatusCode)
        {
            var detail = await response.Content.ReadAsStringAsync();
            _logger.LogError("Brevo trả về {Status}: {Detail}", (int)response.StatusCode, detail);
            throw new InvalidOperationException($"Brevo lỗi {(int)response.StatusCode}");
        }
    }
}
