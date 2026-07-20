package com.patac.testbridge;

import org.json.JSONException;
import org.json.JSONObject;

public final class BridgePayload {
    public final String domain;
    public final String action;
    public final String owner;
    public final int displayId;
    public final boolean value;
    public final JSONObject raw;

    private BridgePayload(
            String domain,
            String action,
            String owner,
            int displayId,
            boolean value,
            JSONObject raw
    ) {
        this.domain = domain;
        this.action = action;
        this.owner = owner;
        this.displayId = displayId;
        this.value = value;
        this.raw = raw;
    }

    public static BridgePayload parse(String payloadText) throws JSONException {
        JSONObject raw = new JSONObject(payloadText);
        return new BridgePayload(
                raw.optString("domain", ""),
                raw.optString("action", ""),
                raw.optString("owner", "unknown"),
                raw.optInt("displayId", 0),
                raw.optBoolean("value", false),
                raw
        );
    }
}
