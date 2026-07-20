package com.patac.testbridge.fsa;

import android.content.Context;

import com.patac.testbridge.BridgePayload;
import com.patac.testbridge.BridgeResult;

public interface FsaBridge {
    BridgeResult handle(Context context, BridgePayload payload);
}
