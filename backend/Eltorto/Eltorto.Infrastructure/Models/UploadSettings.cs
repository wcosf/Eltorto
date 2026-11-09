namespace Eltorto.Infrastructure.Models;

public sealed class UploadSettings
{
    public string BasePath { get; set; } = "storage";
    public int WebpQuality { get; set; } = 70;
    public int MaxDimension { get; set; } = 1920;
    public long MaxPixels { get; set; } = 50_000_000;
    public int MaxFileSizeMb { get; set; } = 15;
}
