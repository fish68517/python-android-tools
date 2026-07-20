package com.patac.testbridge.router;

import android.content.Context;

import com.patac.testbridge.BridgePayload;
import com.patac.testbridge.BridgeResult;
import com.patac.testbridge.fsa.FsaBridge;
import com.patac.testbridge.fsa.RealFsaBridge;

public final class BridgeRouter {
    private static final BridgeRouter INSTANCE = new BridgeRouter(new RealFsaBridge());

    private final FsaBridge fsaBridge;

    private BridgeRouter(FsaBridge fsaBridge) {
        this.fsaBridge = fsaBridge;
    }

    public static BridgeRouter getInstance() {
        return INSTANCE;
    }

    public BridgeResult dispatch(Context context, BridgePayload payload) {
        if ("fsa".equals(payload.domain)) {
            return fsaBridge.handle(context, payload);
        }
        return BridgeResult.ignored("unsupported_domain_" + payload.domain);
    }
}
