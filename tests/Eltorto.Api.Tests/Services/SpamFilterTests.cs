using Eltorto.Application.Services;
using Microsoft.Extensions.Configuration;

namespace Eltorto.Api.Tests.Services;

public class SpamFilterTests
{
    private static SpamFilter CreateFilter(Dictionary<string, string?> settings) =>
        new(new ConfigurationBuilder().AddInMemoryCollection(settings).Build());

    private static Dictionary<string, string?> Defaults() => new()
    {
        ["Spam:Enabled"] = "true",
        ["Spam:Words:0"] = "казино",
        ["Spam:Words:1"] = "casino",
        ["Spam:Stems:0"] = "ставк",
        ["Spam:Stems:1"] = "накрутк",
        ["Spam:Patterns:0"] = "https?://",
        ["Spam:Patterns:1"] = "www\\."
    };

    [Fact]
    public void CleanReview_IsNotSpam()
    {
        var filter = CreateFilter(Defaults());

        Assert.False(filter.IsSpam("Очень вкусный торт, спасибо большое!", SpamContent.Review, out _));
    }

    [Fact]
    public void SpamWord_IsDetected()
    {
        var filter = CreateFilter(Defaults());

        Assert.True(filter.IsSpam("Заходите в наше казино", SpamContent.Review, out var rule));
        Assert.NotNull(rule);
    }

    [Fact]
    public void WordInsideAnotherWord_IsNotSpam()
    {
        var filter = CreateFilter(Defaults());

        Assert.False(filter.IsSpam("Работа выполнена отлично, рекомендую", SpamContent.Review, out _));
    }

    [Fact]
    public void SpamWord_IsCaseInsensitive()
    {
        var filter = CreateFilter(Defaults());

        Assert.True(filter.IsSpam("CASINO online", SpamContent.Review, out _));
    }

    [Fact]
    public void Link_IsDetectedInReview()
    {
        var filter = CreateFilter(Defaults());

        Assert.True(filter.IsSpam("Смотрите https://example.com/promo", SpamContent.Review, out _));
    }

    [Fact]
    public void Stem_MatchesInflection()
    {
        var filter = CreateFilter(Defaults());

        Assert.True(filter.IsSpam("Делайте ставки на спорт", SpamContent.Review, out _));
    }

    [Fact]
    public void Stem_DoesNotMatchAnotherWord()
    {
        var filter = CreateFilter(Defaults());

        Assert.False(filter.IsSpam("Накрутила крем на торт очень аккуратно", SpamContent.Review, out _));
    }

    [Fact]
    public void Order_AllowsReferenceLink()
    {
        var filter = CreateFilter(Defaults());

        Assert.False(filter.IsSpam("Хочу как здесь: https://pinterest.com/pin/123", SpamContent.Order, out _));
    }

    [Fact]
    public void Order_BlocksSpamWord()
    {
        var filter = CreateFilter(Defaults());

        Assert.True(filter.IsSpam("казино на торте", SpamContent.Order, out _));
    }

    [Fact]
    public void DisabledFilter_DoesNotMatch()
    {
        var settings = Defaults();
        settings["Spam:Enabled"] = "false";
        var filter = CreateFilter(settings);

        Assert.False(filter.IsSpam("казино https://example.com", SpamContent.Review, out _));
    }
}
