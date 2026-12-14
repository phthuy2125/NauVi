using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace FoodWiseAi.Api.Services;

/// <summary>
/// Tải ảnh lên Cloudinary (HTTPS) để ảnh không bị mất khi máy chủ khởi động lại (Render free không có ổ đĩa lâu dài).
/// Cấu hình bằng biến môi trường CLOUDINARY_URL = cloudinary://API_KEY:API_SECRET@CLOUD_NAME.
/// Không cấu hình thì IsConfigured = false và các nơi gọi tự dùng thư mục uploads như cũ.
/// </summary>
public interface ICloudImageUploader
{
    bool IsConfigured { get; }
    Task<string> UploadAsync(IFormFile file, string folder, CancellationToken ct = default);
}

public sealed class CloudinaryUploader : ICloudImageUploader
{
    private readonly HttpClient _http;
    private readonly ILogger<CloudinaryUploader> _logger;
    private readonly string? _apiKey;
    private readonly string? _apiSecret;
    private readonly string? _cloudName;

    public CloudinaryUploader(HttpClient http, ILogger<CloudinaryUploader> logger)
    {
        _http = http;
        _logger = logger;
        _http.Timeout = TimeSpan.FromSeconds(60);

        var raw = Environment.GetEnvironmentVariable("CLOUDINARY_URL");
        if (!string.IsNullOrWhiteSpace(raw)
            && Uri.TryCreate(raw.Trim(), UriKind.Absolute, out var uri)
            && uri.Scheme == "cloudinary"
            && !string.IsNullOrEmpty(uri.UserInfo))
        {
            var parts = uri.UserInfo.Split(':', 2);
            if (parts.Length == 2 && !string.IsNullOrEmpty(uri.Host))
            {
                _apiKey = Uri.UnescapeDataString(parts[0]);
                _apiSecret = Uri.UnescapeDataString(parts[1]);
                _cloudName = uri.Host;
            }
        }

        if (!string.IsNullOrWhiteSpace(raw) && !IsConfigured)
        {
            // Không ghi giá trị biến ra log vì chứa API secret
            _logger.LogWarning("CLOUDINARY_URL có giá trị nhưng sai định dạng (cần cloudinary://API_KEY:API_SECRET@CLOUD_NAME, không kèm dấu ngoặc kép hay tiền tố). Ảnh sẽ lưu vào thư mục uploads.");
        }
    }

    public bool IsConfigured => _apiKey != null && _apiSecret != null && _cloudName != null;

    public async Task<string> UploadAsync(IFormFile file, string folder, CancellationToken ct = default)
    {
        if (!IsConfigured) throw new InvalidOperationException("Chưa cấu hình CLOUDINARY_URL.");

        var timestamp = DateTimeOffset.UtcNow.ToUnixTimeSeconds().ToString();
        // Chữ ký: các tham số (trừ file/api_key) sắp xếp theo tên, nối bằng &, cộng api_secret rồi SHA-1
        var toSign = $"folder={folder}&timestamp={timestamp}{_apiSecret}";
        var signature = Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes(toSign))).ToLowerInvariant();

        using var form = new MultipartFormDataContent();
        await using var stream = file.OpenReadStream();
        form.Add(new StreamContent(stream), "file", string.IsNullOrWhiteSpace(file.FileName) ? "upload" : Path.GetFileName(file.FileName));
        form.Add(new StringContent(_apiKey!), "api_key");
        form.Add(new StringContent(timestamp), "timestamp");
        form.Add(new StringContent(folder), "folder");
        form.Add(new StringContent(signature), "signature");

        using var response = await _http.PostAsync($"https://api.cloudinary.com/v1_1/{_cloudName}/image/upload", form, ct);
        var payload = await response.Content.ReadAsStringAsync(ct);
        if (!response.IsSuccessStatusCode)
        {
            _logger.LogError("Cloudinary trả về {Status}: {Detail}", (int)response.StatusCode, payload);
            throw new InvalidOperationException($"Tải ảnh lên Cloudinary thất bại ({(int)response.StatusCode}).");
        }

        using var doc = JsonDocument.Parse(payload);
        var url = doc.RootElement.GetProperty("secure_url").GetString();
        if (string.IsNullOrWhiteSpace(url)) throw new InvalidOperationException("Cloudinary không trả về địa chỉ ảnh.");
        return url;
    }
}

/// <summary>
/// Lưu ảnh bài đăng: dùng Cloudinary khi đã cấu hình, nếu chưa thì lưu vào thư mục uploads/posts như trước.
/// </summary>
public sealed class CloudinaryImageStorage : IImageStorage
{
    private readonly ICloudImageUploader _cloud;
    private readonly LocalImageStorage _local;

    public CloudinaryImageStorage(ICloudImageUploader cloud, LocalImageStorage local)
    {
        _cloud = cloud;
        _local = local;
    }

    public Task<string> SaveAsync(IFormFile image) =>
        _cloud.IsConfigured ? _cloud.UploadAsync(image, "nauvi/posts") : _local.SaveAsync(image);
}
