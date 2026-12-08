#include "release_guard.hpp"
#include <limits>
#include <stdexcept>
int main() {
    using release_guard::stationary;
    if (!stationary(0.130276, 0.0245)) throw std::runtime_error("recorded balance correction rejected");
    if (stationary(.18, 0.) || stationary(.3, 0.)) throw std::runtime_error("leg motion accepted");
    if (stationary(.1, .15) || stationary(.1, .3)) throw std::runtime_error("body rotation accepted");
    if (stationary(std::numeric_limits<double>::quiet_NaN(), 0.) ||
        stationary(0., std::numeric_limits<double>::infinity())) throw std::runtime_error("invalid telemetry accepted");
    using release_guard::Decision;
    release_guard::Settling transient;
    if (transient.update(0., .05, .01) != Decision::Continue ||
        transient.update(.47926, .183415, .0170442) != Decision::Hold ||
        transient.update(.49, .05, .01) != Decision::Hold ||
        transient.update(.68, .05, .01) != Decision::Hold ||
        transient.update(.70, .05, .01) != Decision::Continue)
        throw std::runtime_error("recorded spike must hold, then resume only after stable interval");
    release_guard::Settling persistent;
    if (persistent.update(0., .20, .01) != Decision::Hold ||
        persistent.update(2.99, .20, .01) != Decision::Hold ||
        persistent.update(3.0, .20, .01) != Decision::Abort)
        throw std::runtime_error("persistent leg motion must abort within three seconds");
    release_guard::Settling severe;
    if (severe.update(0., .25, .01) != Decision::Abort)
        throw std::runtime_error("strong leg motion must abort immediately");
    release_guard::Settling turning;
    if (turning.update(0., .05, .15) != Decision::Abort)
        throw std::runtime_error("body rotation must abort immediately");
    release_guard::Settling invalid;
    if (invalid.update(0., std::numeric_limits<double>::quiet_NaN(), .01) != Decision::Abort)
        throw std::runtime_error("invalid input must abort immediately");
    release_guard::Settling repeated;
    bool bounded = false;
    for (int cycle=0; cycle<30 && !bounded; ++cycle) {
        const double start=cycle;
        repeated.update(start,.19,.01);
        const auto quiet=repeated.update(start+.01,.05,.01);
        const auto resumed=repeated.update(start+.22,.05,.01);
        bounded=quiet==Decision::Abort || resumed==Decision::Abort;
    }
    if (!bounded) throw std::runtime_error("repeated spikes must have a bounded total pause");
}
