namespace Eltorto.Application.DTOs;

public sealed record OrderImageDto(string FileName, string Category, string Url, bool IsExternal);
