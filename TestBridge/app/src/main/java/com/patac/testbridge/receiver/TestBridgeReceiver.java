package com.patac.testbridge.receiver;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.util.Log;

import com.patac.testbridge.BridgeConstants;
import com.patac.testbridge.BridgePayload;
import com.patac.testbridge.BridgeResult;
import com.patac.testbridge.router.BridgeRouter;

import org.json.JSONException;

public final class TestBridgeReceiver extends BroadcastReceiver {
    private final BridgeRouter router = BridgeRouter.getInstance();

    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null || !BridgeConstants.ACTION.equals(intent.getAction())) {
            return;
        }

        String payloadText = intent.getStringExtra(BridgeConstants.EXTRA_PAYLOAD);
        if (payloadText == null || payloadText.trim().isEmpty()) {
            Log.w(BridgeConstants.TAG_BRIDGE, "result=REJECTED reason=missing_payload");
            return;
        }

        try {
            BridgePayload payload = BridgePayload.parse(payloadText);
            Log.i(
                    BridgeConstants.TAG_BRIDGE,
                    "request domain=" + payload.domain
                            + " action=" + payload.action
                            + " owner=" + payload.owner
                            + " displayId=" + payload.displayId
                            + " value=" + payload.value
            );
            BridgeResult result = router.dispatch(context, payload);
            Log.i(
                    BridgeConstants.TAG_BRIDGE,
                    "response domain=" + payload.domain
                            + " action=" + payload.action
                            + " owner=" + payload.owner
                            + " result=" + result.result
                            + reasonSuffix(result.reason)
            );
        } catch (JSONException error) {
            Log.e(BridgeConstants.TAG_BRIDGE, "result=REJECTED reason=invalid_json error=" + error.getMessage());
        } catch (RuntimeException error) {
            Log.e(BridgeConstants.TAG_BRIDGE, "result=ERROR error=" + error.getMessage(), error);
        }
    }

    private static String reasonSuffix(String reason) {
        if (reason == null || reason.isEmpty()) {
            return "";
        }
        return " reason=" + reason;
    }
}
