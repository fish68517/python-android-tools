package com.patac.testbridge;

public final class BridgeResult {
    public final boolean accepted;
    public final String result;
    public final String reason;

    private BridgeResult(boolean accepted, String result, String reason) {
        this.accepted = accepted;
        this.result = result;
        this.reason = reason;
    }

    public static BridgeResult applied() {
        return new BridgeResult(true, "APPLIED", "");
    }

    public static BridgeResult rejected(String reason) {
        return new BridgeResult(false, "REJECTED", reason);
    }

    public static BridgeResult ignored(String reason) {
        return new BridgeResult(false, "IGNORED", reason);
    }
}
