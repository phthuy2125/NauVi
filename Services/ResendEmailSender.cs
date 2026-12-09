using System.Net.Http.Headers;
using System.Net.Http.Json;
using FoodWiseAi.Api.Models;
using Microsoft.Extensions.Options;

namespace FoodWiseAi.Api.Services;

/// <summary>
/// Gửi email qua Resend (HTTPS API, cổng 443) — dùng khi môi trường chặn cổng SMTP (Render free).
/// Biến môi trường: RESEND_API_KEY (bắt buộc), RESEND_FROM (tuỳ chọn, mặc định onboarding@resend.dev).
/// Lưu ý: khi chưa xác minh tên miền riêng, Resend chỉ cho gửi tới chính email đăng ký tài khoản Resend.
/// </summary>
public sealed class ResendEmailSender : IEmailSender
{
    private readonly HttpClient _http;
    private readonly SmtpSettings _settings;
    private readonly ILogger<ResendEmailSender> _logger;

    public ResendEmailSender(HttpClient http, IOptions<SmtpSettings> options, ILogger<ResendEmailSender> logger)
    {
        _http = http;
        _settings = options.Value;
        _logger = logger;
        _http.Timeout = TimeSpan.FromSeconds(20);
    }

    public async Task SendAsync(string toEmail, string subject, string htmlBody, string textBody)
    {
        var apiKey = Environment.GetEnvironmentVariable("RESEND_API_KEY");
        if (string.IsNullOrWhiteSpace(apiKey))
        {
            throw new InvalidOperationException("Thiếu RESEND_API_KEY.");
        }

        var fromAddr = Environment.GetEnvironmentVariable("RESEND_FROM");
        if (string.IsNullOrWhiteSpace(fromAddr)) fromAddr = "onboarding@resend.dev";

        using var request = new HttpRequestMessage(HttpMethod.Post, "https://api.resend.com/emails");
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", apiKey);
        request.Content = JsonContent.Create(new
        {
            from = $"{_settings.SenderName} <{fromAddr}>",
            to = new[] { toEmail },
            subject,
            html = htmlBody,
            text = textBody
        });

        using var response = await _http.SendAsync(request);
        if (!response.IsSuccessStatusCode)
        {
            var detail = await response.Content.ReadAsStringAsync();
            _logger.LogError("Resend trả về {Status}: {Detail}", (int)response.StatusCode, detail);
            throw new InvalidOperationException($"Resend lỗi {(int)response.StatusCode}");
        }
    }
}
