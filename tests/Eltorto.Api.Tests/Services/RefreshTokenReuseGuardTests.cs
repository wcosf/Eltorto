using Eltorto.Application.Services;

namespace Eltorto.Api.Tests.Services;

public class RefreshTokenReuseGuardTests
{
    [Fact]
    public void MarkedToken_IsReportedAsRecent()
    {
        var guard = new RefreshTokenReuseGuard();

        guard.MarkUsed("token");

        Assert.True(guard.WasUsedRecently("token", TimeSpan.FromSeconds(90)));
    }

    [Fact]
    public void UnknownToken_IsNotReportedAsRecent()
    {
        var guard = new RefreshTokenReuseGuard();

        Assert.False(guard.WasUsedRecently("unknown", TimeSpan.FromSeconds(90)));
    }
}
