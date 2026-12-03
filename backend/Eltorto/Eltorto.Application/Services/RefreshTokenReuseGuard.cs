using System.Collections.Concurrent;

namespace Eltorto.Application.Services;

public sealed class RefreshTokenReuseGuard
{
    private static readonly TimeSpan Retention = TimeSpan.FromMinutes(5);
    private readonly ConcurrentDictionary<string, DateTimeOffset> _usedAt = new();

    public void MarkUsed(string token)
    {
        var now = DateTimeOffset.UtcNow;
        _usedAt[token] = now;

        foreach (var entry in _usedAt)
        {
            if (now - entry.Value > Retention)
            {
                _usedAt.TryRemove(entry.Key, out _);
            }
        }
    }

    public bool WasUsedRecently(string token, TimeSpan window) =>
        _usedAt.TryGetValue(token, out var usedAt)
        && DateTimeOffset.UtcNow - usedAt <= window;
}
