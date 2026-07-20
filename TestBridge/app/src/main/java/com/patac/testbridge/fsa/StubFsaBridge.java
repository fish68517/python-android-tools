package com.patac.testbridge.fsa;

import android.content.Context;
import android.util.Log;

import com.patac.testbridge.BridgeConstants;
import com.patac.testbridge.BridgePayload;
import com.patac.testbridge.BridgeResult;

public final class StubFsaBridge implements FsaBridge {
    private boolean restModeActive;

    @Override
    public synchronized BridgeResult handle(Context context, BridgePayload payload) {
        if ("set_rest_mode".equals(payload.action)) {
            restModeActive = payload.value;
            logDecision(payload, BridgeResult.applied(), false);
            return BridgeResult.applied();
        }

        if ("set_screen_off".equals(payload.action)) {
            boolean afterRestMode = restModeActive;
            if (afterRestMode && "Mirror".equals(payload.owner) && !payload.value) {
                BridgeResult result = BridgeResult.rejected("rest_mode_priority");
                logDecision(payload, result, true);
                return result;
            }
            BridgeResult result = BridgeResult.applied();
            logDecision(payload, result, afterRestMode);
            return result;
        }

        BridgeResult result = BridgeResult.ignored("unsupported_fsa_action_" + payload.action);
        logDecision(payload, result, restModeActive);
        return result;
    }

    private static void logDecision(BridgePayload payload, BridgeResult result, boolean afterRestMode) {
        Log.i(
                BridgeConstants.TAG_FSA,
                "decision owner=" + payload.owner
                        + " result=" + result.result
                        + " value=" + payload.value
                        + " afterRestMode=" + afterRestMode
                        + " action=" + payload.action
                        + " displayId=" + payload.displayId
                        + reasonSuffix(result.reason)
        );
    }

    private static String reasonSuffix(String reason) {
        if (reason == null || reason.isEmpty()) {
            return "";
        }
        return " reason=" + reason;
    }
}
