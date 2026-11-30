namespace Eltorto.Application.Interfaces.Services;

public enum SpamContent
{
    Review,
    Order
}

public interface ISpamFilter
{
    bool IsSpam(string text, SpamContent content, out string? matchedRule);
}
