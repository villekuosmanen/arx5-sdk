import arx5_interface as arx5
import time
from collections import defaultdict, deque

print("=" * 60)
print("CAN MESSAGE FREQUENCY MONITOR")
print("=" * 60)

interface = "enxa0cec889459b"
model = "L5"

joint_controller_config = arx5.ControllerConfigFactory.get_instance().get_config(
    "joint_controller", 6
)
joint_controller_config.gravity_compensation = False
joint_controller_config.controller_dt = 0.01

USE_MULTITHREADING = True
if USE_MULTITHREADING:
    # Will create another thread that communicates with the arm, so each send_recv_once() will take no time
    # for the main thread to execute. Otherwise (without background send/recv), send_recv_once() will block the
    # main thread until the arm responds (usually 2ms).
    joint_controller_config.background_send_recv = True
else:
    joint_controller_config.background_send_recv = False

robot_config = arx5.RobotConfigFactory.get_instance().get_config(model)
joint_controller = arx5.Arx5JointController(
    robot_config, joint_controller_config, interface
)

# Create a dictionary to track message timestamps for each motor ID
motor_ids = robot_config.motor_id + [robot_config.gripper_motor_id]
message_times = {motor_id: deque(maxlen=50) for motor_id in motor_ids}

print(f"\nMonitoring CAN IDs: {motor_ids}")
print("Move joints to generate traffic...")
print("Press Ctrl+C to stop\n")

prev_positions = None
start_time = time.time()

try:
    while True:
        state = joint_controller.get_joint_state()
        current_time = time.time()

        # Check each joint for position changes
        current_positions = list(state.pos()) + [state.gripper_pos]

        if prev_positions is not None:
            for i, motor_id in enumerate(motor_ids):
                # If position changed, we received a CAN message
                if abs(current_positions[i] - prev_positions[i]) > 1e-6:
                    message_times[motor_id].append(current_time)

        prev_positions = current_positions

        # Print statistics every second
        elapsed = current_time - start_time
        if int(elapsed * 2) % 2 == 0 and elapsed - int(elapsed) < 0.05:
            print(f"\n--- {elapsed:.1f}s ---")

            for idx, motor_id in enumerate(motor_ids):
                times = list(message_times[motor_id])

                if len(times) > 1:
                    # Calculate frequency from last 10 messages
                    recent_times = times[-min(10, len(times)) :]
                    if len(recent_times) > 1:
                        time_span = recent_times[-1] - recent_times[0]
                        freq = (
                            (len(recent_times) - 1) / time_span if time_span > 0 else 0
                        )
                    else:
                        freq = 0

                    # Get time since last message
                    time_since_last = current_time - times[-1]

                    # Determine status
                    if freq < 10:
                        status = "⚠️  SLOW"
                    elif time_since_last > 0.5:
                        status = "⚠️  STALE"
                    else:
                        status = "✓"

                    if idx < len(robot_config.motor_id):
                        name = f"Joint {idx}"
                    else:
                        name = "Gripper "

                    print(
                        f"{status} {name} (ID {motor_id:2d}): {freq:5.1f} Hz | "
                        f"Last msg: {time_since_last*1000:5.0f}ms ago | "
                        f"Total: {len(times):3d} msgs"
                    )
                else:
                    if idx < len(robot_config.motor_id):
                        name = f"Joint {idx}"
                    else:
                        name = "Gripper "
                    print(f"❌ {name} (ID {motor_id:2d}): NO MESSAGES")

        time.sleep(0.02)

except KeyboardInterrupt:
    print("\n\n" + "=" * 60)
    print("FINAL STATISTICS")
    print("=" * 60)

    for idx, motor_id in enumerate(motor_ids):
        times = list(message_times[motor_id])

        if idx < len(robot_config.motor_id):
            name = f"Joint {idx}"
        else:
            name = "Gripper "

        if len(times) > 1:
            total_time = times[-1] - times[0]
            avg_freq = (len(times) - 1) / total_time if total_time > 0 else 0
            print(
                f"{name} (CAN ID {motor_id}): {avg_freq:.1f} Hz average ({len(times)} messages)"
            )
        else:
            print(f"{name} (CAN ID {motor_id}): NO DATA")
