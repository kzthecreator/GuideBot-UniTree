#pragma once
#include <cmath>

namespace release_guard {
enum class Decision { Continue, Hold, Abort };
// Same leg-joint limit as standing acquisition. Small balance corrections
// do not imply base travel. Keep the independent body-rotation guard.
inline bool stationary(double leg_speed, double gyro_speed) {
    return std::isfinite(leg_speed) && std::isfinite(gyro_speed)
        && leg_speed >= 0.0 && gyro_speed >= 0.0
        && leg_speed < 0.18 && gyro_speed < 0.15;
}

class Settling {
public:
    Decision update(double now, double leg_speed, double gyro_speed) {
        if (!std::isfinite(now) || !std::isfinite(leg_speed) || !std::isfinite(gyro_speed)
                || leg_speed < 0.0 || gyro_speed < 0.0 || gyro_speed >= .15
                || leg_speed >= .25 || (last_ >= 0.0 && now < last_))
            return Decision::Abort;
        if (holding_ && last_ >= 0.0) paused_ += now-last_;
        last_ = now;
        if (paused_ >= 5.0) return Decision::Abort;
        if (leg_speed >= .18) {
            if (!holding_) hold_since_ = now;
            holding_ = true;
            quiet_since_ = -1.0;
        }
        if (!holding_) return Decision::Continue;
        if (now-hold_since_ >= 3.0) return Decision::Abort;
        if (leg_speed < .18) {
            if (quiet_since_ < 0.0) quiet_since_ = now;
            if (now-quiet_since_ >= .2) {
                holding_ = false;
                return Decision::Continue;
            }
        }
        return Decision::Hold;
    }
private:
    bool holding_ = false;
    double hold_since_ = -1.0, quiet_since_ = -1.0, last_ = -1.0, paused_ = 0.0;
};
}
