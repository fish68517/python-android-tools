package com.patac.testbridge.fsa;

import android.content.Context;
import android.util.Log;

import com.patac.testbridge.BridgeConstants;
import com.patac.testbridge.BridgePayload;
import com.patac.testbridge.BridgeResult;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;

import patac.manager.PatacServiceManager;
import patac.manager.PatacServiceNotConnectedException;

public final class RealFsaBridge implements FsaBridge {
    private static final int SCREEN_OFF_SCENE = 101;
    private static final String METHOD_SET_SCREEN_OFF_STATE = "setSetScreenOffState";

    private PatacServiceManager serviceManager;
    private Object remoteSettingsManager;
    private Method setScreenOffStateMethod;
    private boolean restModeActive;

    @Override
    public synchronized BridgeResult handle(Context context, BridgePayload payload) {
        if ("set_rest_mode".equals(payload.action)) {
            BridgeResult result = invokeScreenOffState(context, payload.value);
            if (result.accepted) {
                restModeActive = payload.value;
            }
            logDecision(payload, result, false);
            return result;
        }

        if ("set_screen_off".equals(payload.action)) {
            boolean afterRestMode = restModeActive;
            if (afterRestMode && "Mirror".equals(payload.owner) && !payload.value) {
                BridgeResult result = BridgeResult.rejected("rest_mode_priority");
                logDecision(payload, result, true);
                return result;
            }
            BridgeResult result = invokeScreenOffState(context, payload.value);
            logDecision(payload, result, afterRestMode);
            return result;
        }

        BridgeResult result = BridgeResult.ignored("unsupported_fsa_action_" + payload.action);
        logDecision(payload, result, restModeActive);
        return result;
    }

    private BridgeResult invokeScreenOffState(Context context, boolean value) {
        try {
            Object manager = remoteSettingsManager(context);
            Method method = setScreenOffStateMethod;
            if (method == null) {
                method = manager.getClass().getDeclaredMethod(
                        METHOD_SET_SCREEN_OFF_STATE,
                        boolean.class,
                        int.class
                );
                method.setAccessible(true);
                setScreenOffStateMethod = method;
            }
            Object result = method.invoke(manager, value, SCREEN_OFF_SCENE);
            if (result instanceof Boolean && !((Boolean) result)) {
                return BridgeResult.rejected("fsa_return_false");
            }
            return BridgeResult.applied();
        } catch (PatacServiceNotConnectedException error) {
            return BridgeResult.rejected("service_not_connected");
        } catch (NoSuchMethodException error) {
            return BridgeResult.rejected("missing_method_" + METHOD_SET_SCREEN_OFF_STATE);
        } catch (IllegalAccessException error) {
            return BridgeResult.rejected("method_not_accessible");
        } catch (InvocationTargetException error) {
            Throwable cause = error.getCause();
            String detail = cause == null ? error.getClass().getSimpleName() : cause.getClass().getSimpleName();
            return BridgeResult.rejected("fsa_invocation_" + detail);
        } catch (RuntimeException error) {
            return BridgeResult.rejected("fsa_runtime_" + error.getClass().getSimpleName());
        }
    }

    private Object remoteSettingsManager(Context context) throws PatacServiceNotConnectedException {
        if (serviceManager == null) {
            serviceManager = PatacServiceManager.newInstance(context.getApplicationContext());
        }
        if (remoteSettingsManager == null) {
            remoteSettingsManager = serviceManager.getPatacManager(
                    PatacServiceManager.PATAC_REMOTE_SETTINGS_SERVICE
            );
        }
        return remoteSettingsManager;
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
