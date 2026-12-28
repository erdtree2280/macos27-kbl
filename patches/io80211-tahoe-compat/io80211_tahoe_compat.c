// Thin macOS 27.2.1 (26B131) compatibility shim for Tahoe 25G342's IO80211.framework.
//
// Why this exists:
// On Intel Macs running Golden Gate (26B131) with Tahoe 25G342's IO80211Family.kext,
// airportd, and CoreWiFiTahoe.dylib (without OCLP's Broadcom Modern Wireless bundle),
// dyld resolves IO80211.framework from 26B131's shared cache (IO80211-1587.10).
// In 26B131, struct apple80211_scan_result grew from 0x8e0 -> 0x8e8 bytes, so every
// APPLE80211_IOC_SCAN_RESULT (0xb) and APPLE80211_IOC_CURRENT_NETWORK ioctl fails with
// EINVAL (22) in Tahoe 25G342's IO80211Family.kext (which checks req_len == 0x8e0).
//
// Installing Tahoe 25G342's extracted IO80211 as IO80211Tahoe.dylib fixes the ioctl ABI.
// This wrapper takes the IO80211 install name, re-exports IO80211Tahoe.dylib, and supplies
// the 3 exports added in 26B131 plus the 2 lookup tables extended in 26B131 so all 27.2.1
// callers (WiFiAnalytics, WiFiPolicy, CoreWiFi, airportd, sharingd) bind and run cleanly.
//
// Table mappings for apple80211_roam_profile_typetoStr, convertToApple80211Error, and
// Apple80211Get20MhzChannelIndexBitmap match lythka/hao's io80211_compat.c for 26B131.

#include <errno.h>
#include <stdint.h>

#define EXPORT __attribute__((visibility("default")))

EXPORT uint64_t Apple80211Get20MhzChannelIndexBitmap(uint32_t channel, uint32_t flags) {
    unsigned bit;
    if (!(flags & 0x2)) return 0;
    if (flags & 0x8) bit = channel;
    else if (flags & 0x10) bit = ((channel & 0xff) + 24) >> 2;
    else if (flags & 0x2000) bit = (channel & 0xff) >> 2;
    else return 0;
    return (uint64_t)1 << (bit & 63);
}

EXPORT const char *apple80211_motion_state_typetoStr(unsigned int state) {
    switch (state) {
    case 0: return "INVALID";
    case 1: return "UNKNOWN";
    case 2: return "STAIONARY"; // matches 26B131 IO80211 spelling verbatim
    case 3: return "WALKING";
    case 4: return "RUNNING";
    case 5: return "DRIVING";
    case 6: return "MOVING";
    case 7: return "DRIVING_STOP";
    default: return "unknown";
    }
}

EXPORT int Apple80211GetBeaconCache(void *handle, void *buf, uint32_t timeout_sec) {
    (void)handle;
    (void)timeout_sec;
    if (!buf) return 0;
    return ENOTSUP;
}

EXPORT const char *apple80211_roam_profile_typetoStr(int type) {
    switch (type) {
    case 0: return "UNKNOWN";
    case 1: return "SINGLE_BAND_SINGLE_AP";
    case 2: return "DUAL_BAND_SINGLE_AP";
    case 3: return "MULTI_AP";
    case 4: return "DISABLED";
    case 5: return "SUPPRESSION";
    case 6: return "SLEEP";
    case 7: return "ORBI";
    case 8: return "STEERING";
    case 9: return "TRI_BAND_SINGLE_AP";
    case 10: return "TRI_BAND_MULTI_AP";
    case 11: return "DUAL_BAND_NO_5G_SINGLE_AP";
    case 12: return "DUAL_BAND_NO_5G_MULTI_AP";
    case 13: return "ORBI_TRI_BAND";
    case 14: return "UNKNOWN_NO_6G";
    case 15: return "P2P_REAL_TIME_MOBILE";
    case 16: return "COUNT";
    default: return "unknown";
    }
}

EXPORT int convertToApple80211Error(int error) {
    switch ((unsigned)error) {
    case 16: return -3951;          // EBUSY
    case 22: return -3949;          // EINVAL
    case 37: return -3952;          // EALREADY
    case 0xe00002bd: return -3901;  // kIOReturnNoMemory
    case 0xe00002f0: return -3947;  // kIOReturnNotFound
    case 0xe0820442: return -3950;
    case 0xe0822401: return -3948;
    case 0xe0822402: return -3947;
    case 0xe0822407: return -3945;
    case 0xe0822409: return -3899;
    case 0xe082240a: return -3946;
    case 0xe082240b: return -3993;
    case 0xe082240c: return -3994;
    case 0xe082240d: return -3995;
    case 0xe082240e: return -3996;
    case 0xe082240f: return -3997;
    case 0xe0822410: return -3998;
    default: return error;
    }
}
