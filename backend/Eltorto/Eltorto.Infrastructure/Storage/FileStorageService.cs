using Eltorto.Application.Interfaces.Services;
using Eltorto.Infrastructure.Models;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using SkiaSharp;

namespace Eltorto.Infrastructure.Storage;

public sealed class FileStorageService(IOptions<UploadSettings> settings, ILogger<FileStorageService> logger) : IFileStorageService
{
    private static readonly string[] AllowedExtensions = [".jpg", ".jpeg", ".png", ".webp"];

    private readonly UploadSettings _settings = settings.Value;

    public async Task<string> SaveFileAsync(IFormFile file, string category, CancellationToken cancellationToken = default)
    {
        if (file is null || file.Length == 0)
            throw new ArgumentException("Файл не выбран");

        var extension = Path.GetExtension(file.FileName).ToLowerInvariant();
        if (!AllowedExtensions.Contains(extension))
            throw new ArgumentException("Поддерживаются только JPG, PNG и WebP");

        var maxBytes = _settings.MaxFileSizeMb * 1024L * 1024L;
        if (file.Length > maxBytes)
            throw new ArgumentException($"Размер файла не должен превышать {_settings.MaxFileSizeMb} МБ");

        using var source = new MemoryStream();
        await file.CopyToAsync(source, cancellationToken);
        source.Position = 0;

        using var codec = CreateCodec(source);
        if (codec.EncodedFormat is not (SKEncodedImageFormat.Jpeg or SKEncodedImageFormat.Png or SKEncodedImageFormat.Webp))
            throw new ArgumentException("Поддерживаются только JPG, PNG и WebP");

        var info = codec.Info;
        if (info.Width <= 0 || info.Height <= 0 ||
            info.Width > 12000 || info.Height > 12000 ||
            (long)info.Width * info.Height > _settings.MaxPixels)
        {
            throw new ArgumentException("Разрешение изображения слишком большое");
        }

        using var bitmap = SKBitmap.Decode(codec)
            ?? throw new ArgumentException("Не удалось прочитать изображение");

        var oriented = ApplyOrientation(bitmap, codec.EncodedOrigin);
        try
        {
            var work = oriented ?? bitmap;
            var resized = ResizeIfNeeded(work);
            try
            {
                if (resized is not null)
                {
                    work = resized;
                }

                using var image = SKImage.FromBitmap(work);
                using var data = image.Encode(SKEncodedImageFormat.Webp, _settings.WebpQuality)
                    ?? throw new ArgumentException("Не удалось сконвертировать изображение в WebP");

                var directory = EnsureDirectory(category);
                var fileName = $"{Guid.NewGuid():N}.webp";
                var filePath = Path.Combine(directory, fileName);
                await File.WriteAllBytesAsync(filePath, data.ToArray(), cancellationToken);

                logger.LogInformation(
                    "[FILEOPS] Image saved: {FilePath} ({Width}x{Height}), {OriginalBytes} -> {SavedBytes} bytes",
                    filePath, work.Width, work.Height, file.Length, data.Size);

                return fileName;
            }
            finally
            {
                resized?.Dispose();
            }
        }
        finally
        {
            oriented?.Dispose();
        }
    }

    public Stream? OpenRead(string fileName, string category)
    {
        if (string.IsNullOrEmpty(fileName))
            return null;

        var filePath = Path.Combine(GetCategoryPath(category), fileName);
        return File.Exists(filePath) ? File.OpenRead(filePath) : null;
    }

    public string GetFileUrl(string fileName, string category)
    {
        if (string.IsNullOrEmpty(fileName))
            return string.Empty;

        var encoded = Uri.EscapeDataString(fileName);
        return $"/storage/{category}/{encoded}";
    }

    public async Task DeleteFileAsync(string fileName, string category, CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrEmpty(fileName))
            return;

        var filePath = Path.Combine(GetCategoryPath(category), fileName);

        if (File.Exists(filePath))
        {
            await Task.Run(() => File.Delete(filePath), cancellationToken);
            logger.LogInformation("[FILEOPS] File deleted: {FilePath}", filePath);
        }
    }

    private static SKCodec CreateCodec(Stream stream)
    {
        try
        {
            return SKCodec.Create(stream)
                ?? throw new ArgumentException("Файл не является корректным изображением");
        }
        catch (ArgumentException)
        {
            throw;
        }
        catch (Exception ex)
        {
            throw new ArgumentException("Файл не является корректным изображением", ex);
        }
    }

    private static SKBitmap? ApplyOrientation(SKBitmap bitmap, SKEncodedOrigin origin)
    {
        if (origin is SKEncodedOrigin.TopLeft or SKEncodedOrigin.Default)
            return null;

        var swap = origin is SKEncodedOrigin.LeftTop or SKEncodedOrigin.RightTop or SKEncodedOrigin.RightBottom or SKEncodedOrigin.LeftBottom;
        var width = swap ? bitmap.Height : bitmap.Width;
        var height = swap ? bitmap.Width : bitmap.Height;

        var result = new SKBitmap(new SKImageInfo(width, height, bitmap.ColorType, bitmap.AlphaType));
        using var canvas = new SKCanvas(result);
        canvas.Clear(SKColors.Transparent);

        var matrix = origin switch
        {
            SKEncodedOrigin.TopRight => new SKMatrix { ScaleX = -1, ScaleY = 1, TransX = bitmap.Width, Persp2 = 1 },
            SKEncodedOrigin.BottomRight => new SKMatrix { ScaleX = -1, ScaleY = -1, TransX = bitmap.Width, TransY = bitmap.Height, Persp2 = 1 },
            SKEncodedOrigin.BottomLeft => new SKMatrix { ScaleX = 1, ScaleY = -1, TransY = bitmap.Height, Persp2 = 1 },
            SKEncodedOrigin.LeftTop => new SKMatrix { ScaleX = 0, SkewX = 1, SkewY = 1, ScaleY = 0, Persp2 = 1 },
            SKEncodedOrigin.RightTop => new SKMatrix { ScaleX = 0, SkewX = -1, SkewY = 1, ScaleY = 0, TransX = bitmap.Height, Persp2 = 1 },
            SKEncodedOrigin.RightBottom => new SKMatrix { ScaleX = 0, SkewX = -1, SkewY = -1, ScaleY = 0, TransX = bitmap.Height, TransY = bitmap.Width, Persp2 = 1 },
            SKEncodedOrigin.LeftBottom => new SKMatrix { ScaleX = 0, SkewX = 1, SkewY = -1, ScaleY = 0, TransY = bitmap.Width, Persp2 = 1 },
            _ => SKMatrix.Identity
        };

        canvas.SetMatrix(matrix);
        canvas.DrawBitmap(bitmap, 0, 0);
        canvas.Flush();
        return result;
    }

    private SKBitmap? ResizeIfNeeded(SKBitmap bitmap)
    {
        var maxSide = Math.Max(bitmap.Width, bitmap.Height);
        if (maxSide <= _settings.MaxDimension)
            return null;

        var scale = (double)_settings.MaxDimension / maxSide;
        var width = Math.Max(1, (int)Math.Round(bitmap.Width * scale));
        var height = Math.Max(1, (int)Math.Round(bitmap.Height * scale));

        return bitmap.Resize(
            new SKImageInfo(width, height, bitmap.ColorType, bitmap.AlphaType),
            new SKSamplingOptions(SKFilterMode.Linear, SKMipmapMode.Linear));
    }

    private string EnsureDirectory(string category)
    {
        var directory = GetCategoryPath(category);
        Directory.CreateDirectory(directory);
        return directory;
    }

    private string GetCategoryPath(string category)
    {
        return Path.Combine(Directory.GetCurrentDirectory(), _settings.BasePath, category);
    }
}
