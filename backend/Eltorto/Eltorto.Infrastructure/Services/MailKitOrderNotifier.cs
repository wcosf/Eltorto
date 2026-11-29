using Eltorto.Application.DTOs;
using Eltorto.Application.Interfaces.Services;
using MailKit.Net.Smtp;
using MailKit.Security;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.Logging;
using MimeKit;
using SkiaSharp;

namespace Eltorto.Infrastructure.Services;

public sealed class MailKitOrderNotifier : IOrderNotifier
{
    private readonly IConfiguration _configuration;
    private readonly ILogger<MailKitOrderNotifier> _logger;
    private readonly IFileStorageService _fileStorage;

    public MailKitOrderNotifier(
        IConfiguration configuration,
        ILogger<MailKitOrderNotifier> logger,
        IFileStorageService fileStorage)
    {
        _configuration = configuration;
        _logger = logger;
        _fileStorage = fileStorage;
    }

    public async Task SendOrderCreatedAsync(OrderDto order, string toEmail, IReadOnlyList<OrderImageDto> images, CancellationToken cancellationToken = default)
    {
        var host = _configuration["Smtp:Host"];
        if (string.IsNullOrWhiteSpace(host))
        {
            _logger.LogInformation("[EMAIL] SMTP is not configured, skipping notification for order {OrderId}", order.Id);
            return;
        }

        var port = int.TryParse(_configuration["Smtp:Port"], out var parsedPort) ? parsedPort : 587;
        var userName = _configuration["Smtp:UserName"];
        var password = _configuration["Smtp:Password"];
        var from = string.IsNullOrWhiteSpace(_configuration["Smtp:From"])
            ? "no-reply@eltorto.ru"
            : _configuration["Smtp:From"]!;

        var message = new MimeMessage();
        message.From.Add(new MailboxAddress("Eltorto", from));
        message.To.Add(MailboxAddress.Parse(toEmail));
        message.Subject = $"Новый заказ №{order.Id}";
        message.Body = BuildBody(order, images);

        using var client = new SmtpClient { Timeout = 15_000 };

        var socketOptions = port == 465 ? SecureSocketOptions.SslOnConnect : SecureSocketOptions.StartTls;

        try
        {
            await client.ConnectAsync(host, port, socketOptions, cancellationToken);

            if (!string.IsNullOrEmpty(userName))
            {
                await client.AuthenticateAsync(userName, password, cancellationToken);
            }

            await client.SendAsync(message, cancellationToken);
            await client.DisconnectAsync(true, cancellationToken);

            _logger.LogInformation("[EMAIL] Order notification sent for order {OrderId} to {ToEmail}", order.Id, toEmail);
        }
        finally
        {
            (message.Body as IDisposable)?.Dispose();
        }
    }

    private MimeEntity BuildBody(OrderDto order, IReadOnlyList<OrderImageDto> images)
    {
        if (images.Count == 0)
        {
            return new TextPart("html") { Text = OrderEmailHtmlBuilder.BuildOrderCreatedHtml(order, []) };
        }

        var related = new MultipartRelated();
        var emailImages = new List<OrderEmailImage>(images.Count);
        var parts = new List<MimePart>(images.Count);
        var index = 0;

        foreach (var image in images)
        {
            string? contentId = null;

            if (!image.IsExternal)
            {
                contentId = $"order-image-{++index}@eltorto";
                var part = CreateImagePart(order.Id, image, contentId);
                if (part is null)
                {
                    contentId = null;
                }
                else
                {
                    parts.Add(part);
                }
            }

            emailImages.Add(new OrderEmailImage(image.Url, contentId));
        }

        related.Add(new TextPart("html") { Text = OrderEmailHtmlBuilder.BuildOrderCreatedHtml(order, emailImages) });

        foreach (var part in parts)
        {
            related.Add(part);
        }

        return related;
    }

    private MimePart? CreateImagePart(int orderId, OrderImageDto image, string contentId)
    {
        try
        {
            using var source = _fileStorage.OpenRead(image.FileName, image.Category);
            if (source is null)
            {
                return null;
            }

            using var bitmap = SKBitmap.Decode(source);
            if (bitmap is null)
            {
                return null;
            }

            using var skImage = SKImage.FromBitmap(bitmap);
            using var data = skImage.Encode(SKEncodedImageFormat.Jpeg, 82);
            if (data is null)
            {
                return null;
            }

            return new MimePart("image", "jpeg")
            {
                ContentId = contentId,
                ContentDisposition = new ContentDisposition(ContentDisposition.Inline),
                Content = new MimeContent(new MemoryStream(data.ToArray()))
            };
        }
        catch (Exception ex)
        {
            _logger.LogWarning(ex, "[EMAIL] Failed to attach image {FileName} to order {OrderId}", image.FileName, orderId);
            return null;
        }
    }
}
