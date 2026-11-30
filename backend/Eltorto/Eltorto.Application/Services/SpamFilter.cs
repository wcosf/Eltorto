using System.Text.RegularExpressions;
using Eltorto.Application.Interfaces.Services;
using Microsoft.Extensions.Configuration;

namespace Eltorto.Application.Services;

public sealed class SpamFilter : ISpamFilter
{
    private readonly IReadOnlyList<Regex> _textRules;
    private readonly IReadOnlyList<Regex> _patternRules;

    public SpamFilter(IConfiguration configuration)
    {
        var section = configuration.GetSection("Spam");
        var enabled = !string.Equals(configuration["Spam:Enabled"], "false", StringComparison.OrdinalIgnoreCase);
        if (!enabled)
        {
            _textRules = [];
            _patternRules = [];
            return;
        }

        var textRules = new List<Regex>();
        foreach (var word in ReadValues(section, "Words"))
        {
            var pattern = $@"(?<![\p{{L}}\p{{N}}_]){Regex.Escape(word)}(?![\p{{L}}\p{{N}}_])";
            textRules.Add(new Regex(pattern, RegexOptions.IgnoreCase | RegexOptions.Compiled | RegexOptions.CultureInvariant));
        }

        foreach (var stem in ReadValues(section, "Stems"))
        {
            var pattern = $@"(?<![\p{{L}}\p{{N}}_]){Regex.Escape(stem)}";
            textRules.Add(new Regex(pattern, RegexOptions.IgnoreCase | RegexOptions.Compiled | RegexOptions.CultureInvariant));
        }

        var patternRules = new List<Regex>();
        foreach (var pattern in ReadValues(section, "Patterns"))
        {
            patternRules.Add(new Regex(pattern, RegexOptions.IgnoreCase | RegexOptions.Compiled | RegexOptions.CultureInvariant));
        }

        _textRules = textRules;
        _patternRules = patternRules;
    }

    public bool IsSpam(string text, SpamContent content, out string? matchedRule)
    {
        matchedRule = null;
        if (string.IsNullOrWhiteSpace(text))
        {
            return false;
        }

        foreach (var rule in _textRules)
        {
            if (rule.IsMatch(text))
            {
                matchedRule = rule.ToString();
                return true;
            }
        }

        if (content != SpamContent.Review)
        {
            return false;
        }

        foreach (var rule in _patternRules)
        {
            if (rule.IsMatch(text))
            {
                matchedRule = rule.ToString();
                return true;
            }
        }

        return false;
    }

    private static IEnumerable<string> ReadValues(IConfigurationSection section, string key) =>
        section.GetSection(key).GetChildren()
            .Select(child => child.Value?.Trim())
            .Where(value => !string.IsNullOrWhiteSpace(value))
            .Select(value => value!);
}
