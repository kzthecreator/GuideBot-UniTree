#include "sequence_library.hpp"
#include "motion_interrupt.hpp"
#include "motion_deadline.hpp"

#include <cmath>
#include <cstdlib>
#include <fstream>
#include <stdexcept>
#include <string>
#include <sys/stat.h>

#define require(value) do { if (!(value)) throw std::runtime_error( \
    "sequence library test failed at line " + std::to_string(__LINE__)); } while (false)

void write_frame(std::ofstream& output, double duration, double first_joint) {
    output << duration << " " << first_joint;
    for (size_t i = 1; i < standing_motion::kArmJoints; ++i) output << " 0";
    output << "\n";
}

int main() {
    motion_deadline::check(103., .9, 102.);
    motion_deadline::check(0., 100., 102.);  // Explicit manual legacy command.
    for (double deadline : {102., 102.94, std::nan("")}) {
        bool rejected = false;
        try { motion_deadline::check(deadline, .9, 102.); }
        catch (const std::runtime_error&) { rejected = true; }
        require(rejected);
    }
    char temporary[] = "/tmp/g1-sequence-test-XXXXXX";
    const char* created = mkdtemp(temporary);
    require(created != nullptr);
    const std::string root = created;
    require(mkdir((root + "/poses").c_str(), 0700) == 0);
    require(mkdir((root + "/poses/basic").c_str(), 0700) == 0);
    require(mkdir((root + "/motions").c_str(), 0700) == 0);
    require(mkdir((root + "/motions/reception").c_str(), 0700) == 0);
    {
        std::ofstream file(root + "/poses/basic/B_Neutral_Rest.dat");
        file << "1\n14\n";
        write_frame(file, 0.3, 0);
    }
    {
        std::ofstream file(root + "/motions/reception/B_Open_Hold.dat");
        file << "3\n14\n";
        write_frame(file, 0.3, 0.02);
        write_frame(file, 0.5, 0.04);
        write_frame(file, 0.5, 0.02);
    }
    {
        std::ofstream file(root + "/catalog.json");
        file << R"({"schema_version":1,"actions":[{"name":"B_Neutral_Rest","category":"basic","priority":"P0","type":"pose"},{"name":"B_Open_Hold","category":"reception","priority":"P0","type":"motion"}]})";
    }
    const motion_catalog::Library library{
        motion_catalog::Catalog::load(root + "/catalog.json", 2),
        root + "/motions", root + "/metadata", false, root + "/poses"};
    sequence_library::JointLimits limits;
    limits.minimum.fill(-1);
    limits.maximum.fill(1);
    const auto definition = sequence_library::parse(nlohmann::json::parse(R"({
      "sequence_name":"greet_guest",
      "steps":[
        {"type":"pose","name":"B_Neutral_Rest","hold_ms":300},
        {"type":"motion","name":"B_Open_Hold","duration_ms":1200,"hold_ms":800,"transition_ms":400},
        {"type":"pose","name":"B_Neutral_Rest","hold_ms":300,"transition_ms":500}
      ]})"));
    standing_motion::ArmPose actual{};
    const auto resolved = sequence_library::resolve(definition, library, limits, actual);
    require(resolved.waypoints.size() == 7);
    require(resolved.sequence_step_end == std::vector<size_t>({1, 5, 7}));
    require(std::abs(resolved.waypoints[1].arm[0] - 0.02) < 1e-9);
    require(std::abs(resolved.waypoints[4].requested_duration - 0.8) < 1e-9);
    const auto plan = standing_motion::make_plan(actual, 0, 0, resolved.waypoints);
    require(plan.total_duration >= 3.5);
    double elapsed = 0;
    for (const auto& segment : plan.segments) {
        elapsed += segment.duration;
        const double left = standing_motion::sample(plan, elapsed - 1e-5).arm[0];
        const double right = standing_motion::sample(plan, elapsed + 1e-5).arm[0];
        require(std::abs(left - right) < 1e-4);
    }
    double segment_start = 0;
    for (const auto& segment : plan.segments) {
        require(std::abs(standing_motion::sample(plan, segment_start + segment.duration * 0.25).arm[0] -
            (segment.from[0] + (segment.to[0] - segment.from[0]) * 0.25)) < 1e-9);
        segment_start += segment.duration;
    }
    require(std::abs(standing_motion::sample(plan, plan.total_duration).arm[0]) < 1e-9);

    // A compiled timeline keeps even zero-displacement entry intervals and
    // does not inject the legacy 0.5s correction into its prepared B_Neutral_Rest start.
    auto complete = sequence_library::parse(nlohmann::json::parse(R"({
      "sequence_name":"complete_timeline", "preserve_transition":true,
      "steps":[{"type":"pose","name":"B_Neutral_Rest","transition_ms":200,"hold_ms":300},
               {"type":"motion","name":"B_Open_Hold","transition_ms":400,
                "duration_ms":1200,"hold_ms":600}]
    })"));
    auto measured_gap = actual;
    measured_gap[0] = 0.01;
    const auto continuous = sequence_library::resolve(complete, library, limits, actual, measured_gap);
    const auto continuous_plan = standing_motion::make_plan(actual, 0, 0, continuous.waypoints);
    require(std::abs(continuous_plan.total_duration - 2.7) < 1e-9);
    require(std::abs(continuous.waypoints.front().requested_duration - 0.2) < 1e-9);
    bool bad_flag_rejected = false;
    try { sequence_library::parse(nlohmann::json::parse(
        R"({"sequence_name":"bad","preserve_transition":1,"steps":[{"type":"pose","name":"B_Neutral_Rest"}]})")); }
    catch (const std::runtime_error&) { bad_flag_rejected = true; }
    require(bad_flag_rejected);

    auto weighted = sequence_library::parse(nlohmann::json::parse(R"({
      "sequence_name":"timing_preview",
      "steps":[{"type":"motion","name":"B_Open_Hold","duration_ms":4000}]
    })"));
    weighted.steps.front().preview_weights = {1.0, 3.0};
    const auto weighted_action = sequence_library::resolve(weighted, library, limits, actual);
    require(weighted_action.waypoints.size() == 3);
    require(std::abs(weighted_action.waypoints[1].requested_duration - 1.0) < 1e-9);
    require(std::abs(weighted_action.waypoints[2].requested_duration - 3.0) < 1e-9);

    // Runtime (not preview) must preserve independently planned frame intervals.
    auto independent = sequence_library::parse(nlohmann::json::parse(R"({
      "sequence_name":"independent_keywords", "preserve_transition":true,
      "steps":[{"type":"motion","name":"B_Open_Hold","transition_ms":1000,
                "duration_ms":4000,"core_weights":[1,3]}]
    })"));
    const auto independent_action = sequence_library::resolve(independent, library, limits, actual, actual, false);
    require(independent_action.waypoints.size()==3);
    require(std::abs(independent_action.waypoints[0].requested_duration-1.)<1e-9);
    require(std::abs(independent_action.waypoints[1].requested_duration-1.)<1e-9);
    require(std::abs(independent_action.waypoints[2].requested_duration-3.)<1e-9);

    auto profiled = weighted;
    auto& timed = profiled.steps.front();
    timed.duration_ms = 0;
    timed.preview_weights.clear();
    timed.total_ms = 6000;
    timed.timing_profile = motion_catalog::TimingProfile::parse(nlohmann::json::parse(R"({
      "phase_weights":{"transition":1,"core":4,"hold":1},
      "minimum_total_ms":12000,"frame_weights":[1,3]
    })"), 3);
    const auto timed_action = sequence_library::resolve(profiled, library, limits, actual, actual, true);
    require(timed_action.play_style_preview);
    require(timed_action.waypoints.size() == 4);
    const std::array<double, 4> expected{{2, 2, 6, 2}};
    for (size_t i = 0; i < expected.size(); ++i)
        require(std::abs(timed_action.waypoints[i].requested_duration - expected[i]) < 1e-9);
    auto nearby_measured = actual;
    nearby_measured[0] = 0.01;
    const auto tracked_timing = sequence_library::resolve(
        profiled, library, limits, actual, nearby_measured, true);
    require(tracked_timing.waypoints.size() == timed_action.waypoints.size());
    timed.total_ms = 24000;
    const auto longer = sequence_library::resolve(profiled, library, limits, actual, actual, true);
    for (size_t i = 0; i < expected.size(); ++i)
        require(std::abs(longer.waypoints[i].requested_duration - 2 * expected[i]) < 1e-9);
    timed.total_ms = 3000;
    timed.timing_profile.minimum_total_ms = 3000;
    auto far_start = actual;
    far_start[0] = -0.9;
    const auto three_second_action = sequence_library::resolve(
        profiled, library, limits, far_start, far_start, true);
    const auto three_second_plan = standing_motion::make_plan(
        far_start, 0, 0, three_second_action.waypoints);
    require(std::abs(three_second_plan.total_duration - 3.0) < 1e-9);
    timed.total_ms = 1;
    timed.timing_profile.minimum_total_ms = 1;
    const auto constrained = sequence_library::resolve(profiled, library, limits, actual, actual, true);
    const auto constrained_plan = standing_motion::make_plan(actual, 0, 0, constrained.waypoints);
    require(std::abs(constrained_plan.total_duration - 0.001) < 1e-12);
    for (size_t i = 0; i < expected.size(); ++i) {
        require(std::abs(constrained.waypoints[i].requested_duration /
                         constrained.waypoints[0].requested_duration - expected[i] / expected[0]) < 1e-9);
        require(std::abs(constrained_plan.segments[i].duration -
                         constrained.waypoints[i].requested_duration) < 1e-9);
    }
    require(std::abs(standing_motion::sample(constrained_plan,
        constrained_plan.segments.front().duration * 0.25).arm[0] - 0.005) < 1e-12);
    bool mixed_rejected = false;
    try { sequence_library::parse(nlohmann::json::parse(R"({
      "sequence_name":"mixed","steps":[{"type":"motion","name":"B_Open_Hold",
      "total_ms":6000,"duration_ms":1000}]})")); }
    catch (const std::runtime_error&) { mixed_rejected = true; }
    require(mixed_rejected);

    weighted.steps.front().duration_ms = 20;
    const auto linear_action = sequence_library::resolve(
        weighted, library, limits, actual, actual, true);
    require(linear_action.play_style_preview);
    require(linear_action.waypoints.front().interpolation ==
            standing_motion::Interpolation::PlayLinear);
    require(linear_action.waypoints[1].interpolation ==
            standing_motion::Interpolation::PlayLinear);
    require(linear_action.waypoints[2].interpolation ==
            standing_motion::Interpolation::PlayLinear);
    const auto linear_plan = standing_motion::make_plan(actual, 0, 0,
                                                       linear_action.waypoints);
    require(std::abs(linear_plan.segments[1].duration - 0.005) < 1e-9);
    require(std::abs(linear_plan.segments[2].duration - 0.015) < 1e-9);
    const auto formal_linear = sequence_library::resolve(weighted, library, limits, actual);
    const auto formal_plan = standing_motion::make_plan(actual, 0, 0, formal_linear.waypoints);
    require(std::abs(formal_plan.segments[1].duration - 0.005) < 1e-9);

    standing_motion::ArmPose measured{};
    measured[0] = 0.02;
    const auto direct = sequence_library::resolve(
        weighted, library, limits, actual, measured, true);
    require(direct.waypoints.size() == linear_action.waypoints.size());
    const auto reconciled = sequence_library::resolve(definition, library, limits, actual, measured);
    require(reconciled.waypoints.size() == resolved.waypoints.size() + 2);
    require(std::abs(reconciled.waypoints.front().arm[0] - measured[0]) < 1e-9);
    const auto reconciled_plan = standing_motion::make_plan(actual, 0, 0, reconciled.waypoints);
    require(std::abs(standing_motion::sample(reconciled_plan, 0).arm[0]) < 1e-9);
    for (double allowed_gap : {0.035737, 0.04, 0.299999, 0.3}) {
        measured[0] = allowed_gap;
        const auto allowed = sequence_library::resolve(definition, library, limits, actual, measured);
        require(!allowed.waypoints.empty());
    }
    measured[0] = 0.300001;
    bool gap_rejected = false;
    try { sequence_library::resolve(definition, library, limits, actual, measured); }
    catch (const std::runtime_error& error) {
        gap_rejected = true;
        const std::string message = error.what();
        require(message.find("joint=left_shoulder_pitch") != std::string::npos);
        require(message.find("gap_rad=0.300001") != std::string::npos);
        require(message.find("actual_rad=0.300001") != std::string::npos);
        require(message.find("commanded_rad=0.000000") != std::string::npos);
        require(message.find("limit_rad=0.300000") != std::string::npos);
    }
    require(gap_rejected);

    motion_interrupt::Player player(actual);
    player.start(resolved);
    player.tick(plan.segments[0].duration + plan.segments[1].duration + 0.1);
    player.interrupt();
    player.tick(player.brake_duration());
    require(player.state() == motion_interrupt::State::Paused);
    require(player.checkpoint().step_name == "B_Open_Hold");
    player.resume();
    player.tick(30);
    require(player.state() == motion_interrupt::State::Idle);

    {
        std::ofstream file(root + "/motions/reception/B_Open_Hold.dat");
        file << "1\n14\n";
        write_frame(file, 0.3, 0.08);
    }
    auto target = sequence_library::parse(nlohmann::json::parse(R"({
      "sequence_name":"point_target",
      "steps":[{"type":"motion","name":"B_Open_Hold","duration_ms":1200,
                "transition_ms":400,"hold_ms":300}]
    })"));
    const auto target_asset = library.load_asset("B_Open_Hold", true);
    require(target_asset.nominal_duration_ms == 0);
    require(target_asset.keyframe_times_ms == std::vector<int>({0}));
    const auto target_action = sequence_library::resolve(target, library, limits, actual);
    require(target_action.waypoints.size() == 2);
    require(std::abs(target_action.waypoints[0].requested_duration - 1.2) < 1e-9);
    require(std::abs(target_action.waypoints[1].requested_duration - 0.3) < 1e-9);
    const auto target_plan = standing_motion::make_plan(actual, 0, 0, target_action.waypoints);
    require(std::abs(standing_motion::sample(target_plan, target_plan.total_duration).arm[0] - 0.08) < 1e-9);
    auto default_target = sequence_library::parse(nlohmann::json::parse(R"({
      "sequence_name":"point_default",
      "steps":[{"type":"motion","name":"B_Open_Hold","hold_ms":300}]
    })"));
    require(sequence_library::resolve(default_target, library, limits, actual).waypoints.size() == 2);
    const auto already_there = target_asset.waypoints.front().arm;
    default_target.steps.front().hold_ms = 0;
    require(sequence_library::resolve(default_target, library, limits, already_there)
            .waypoints.size() == 1);

    limits.maximum[0] = 0.03;
    bool rejected = false;
    try { sequence_library::resolve(definition, library, limits, actual); }
    catch (const std::runtime_error&) { rejected = true; }
    require(rejected);

    const std::string source = __FILE__;
    const std::string project = source.substr(0, source.rfind("/test/"));
    const auto saved_limits = sequence_library::JointLimits::load(
        project + "/developer/config/robot/arm_joint_limits.json");
    require(saved_limits.verified);
    return 0;
}
