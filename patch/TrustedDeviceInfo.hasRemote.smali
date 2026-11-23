
# Added by LyraHasRemoteFix: TeleService (HyperOS 4) calls hasRemote(), missing in SDK 5.0.136.
# Same pattern as hasWlan()/hasBle()/hasP2p(); MediumType.REMOTE = 0x40000.
.method public hasRemote()Z
    .locals 2
    iget v0, p0, Lcom/xiaomi/continuity/networking/TrustedDeviceInfo;->mMediumTypes:I
    const/high16 v1, 0x40000
    and-int/2addr v0, v1
    if-ne v0, v1, :cond_0
    const/4 v0, 0x1
    goto :goto_0
    :cond_0
    const/4 v0, 0x0
    :goto_0
    return v0
.end method
