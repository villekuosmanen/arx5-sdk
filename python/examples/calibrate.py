import os
import sys
import time
import click

import threading

ROOT_DIR = os.path.dirname(os.path.dirname(__file__))
sys.path.append(ROOT_DIR)
os.chdir(ROOT_DIR)
import arx5_interface as arx5


@click.command()
@click.argument("model")  # ARX arm model: X5 or L5
@click.argument("interface")  # can bus name (can0 etc.)
@click.argument("joint_id")
def calibrate_joint(model: str, interface: str, joint_id: int):
    if type(joint_id) == str:
        joint_id = int(joint_id)
    joint_controller_config = arx5.ControllerConfigFactory.get_instance().get_config("joint_controller", 6)
    joint_controller_config.gravity_compensation = False
    robot_config = arx5.RobotConfigFactory.get_instance().get_config(model)
    joint_controller = arx5.Arx5JointController(robot_config, joint_controller_config, interface)
    gain = arx5.Gain(joint_controller.get_robot_config().joint_dof)
    joint_controller.set_gain(gain)
    joint_controller.calibrate_joint(joint_id)
    while True:
        state = joint_controller.get_joint_state()
        pos = state.pos()
        print(", ".join([f"{x:.3f}" for x in pos]))
        time.sleep(0.1)


@click.command()
@click.argument("model")  # ARX arm model: X5 or L5
@click.argument("interface")  # can bus name (can0 etc.)
def calibrate_gripper(model: str, interface: str):
    joint_controller_config = arx5.ControllerConfigFactory.get_instance().get_config("joint_controller", 6)
    joint_controller_config.gravity_compensation = False
    joint_controller_config.controller_dt = 0.01
    joint_controller_config.background_send_recv = True

    robot_config = arx5.RobotConfigFactory.get_instance().get_config(model)
    joint_controller = arx5.Arx5JointController(robot_config, joint_controller_config, interface)
    joint_controller.calibrate_gripper()


@click.command()
@click.argument("model")  # ARX arm model: X5 or L5
@click.argument("interface")  # can bus name (can0 etc.)
def check_motor_movements(model: str, interface: str):
    joint_controller_config = arx5.ControllerConfigFactory.get_instance().get_config("joint_controller", 6)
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
    joint_controller = arx5.Arx5JointController(robot_config, joint_controller_config, interface)
    joint_controller.set_log_level(arx5.LogLevel.DEBUG)
    while True:
        state = joint_controller.get_joint_state()
        pos = state.pos()
        print(", ".join([f"{x:.3f}" for x in pos]))

        ts = time.time()
        print(f"time: {(state.timestamp):.3f}")
        if not USE_MULTITHREADING:
            joint_controller.recv_once()
            time.sleep(0.0002)
        else:
            time.sleep(joint_controller_config.controller_dt)


if __name__ == "__main__":

    with open('/proc/sys/net/core/rmem_max', 'w') as f:
        f.write('2048000000')  # 256GB

    check_motor_movements()
    # calibrate_joint()
    # calibrate_gripper()
