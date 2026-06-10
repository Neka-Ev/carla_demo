"""
欢迎使用 CARLA 手动控制界面。

使用方向键或 WASD 键进行控制。

    W            : 油门
    S            : 刹车
    A/D          : 向左/向右 转向
    Q            : 切换前后档（倒档）
    Space        : 手刹
    P            : 切换自动驾驶（Autopilot）
    M            : 切换手动变速/自动变速
    ,/.          : 挂档 上/下
    CTRL + W     : 切换恒速模式（默认 60 km/h）

    L            : 切换车灯模式
    SHIFT + L    : 切换远光灯
    Z/X          : 左/右 转向灯
    I            : 切换车内照明

    TAB          : 切换传感器位置
    ` 或 N       : 下一个传感器
    [1-9]        : 切换到指定传感器 [1-9]
    G            : 切换雷达可视化
    C            : 切换天气（Shift+C 反向）
    Backspace    : 切换车辆

    O            : 打开/关闭车辆所有车门
    T            : 切换车辆遥测显示

    V            : 选择下一个地图图层（Shift+V 反向）
    B            : 加载/卸载当前选中地图图层（Shift+B 卸载）

    R            : 切换图像保存录制

    CTRL + R     : 切换仿真录制（会替换之前录制）
    CTRL + P     : 回放最近一次录制的仿真
    CTRL + +     : 将回放起始时间增加 1 秒（+SHIFT = 10 秒）
    CTRL + -     : 将回放起始时间减少 1 秒（+SHIFT = 10 秒）

    F1           : 切换 HUD（信息显示）
    H/?          : 切换帮助面板
    ESC          : 退出
"""

from __future__ import print_function


# ==============================================================================
# -- find carla module ---------------------------------------------------------
# ==============================================================================


from utils.carla_setup import setup_carla_path

setup_carla_path()


# ==============================================================================
# -- imports -------------------------------------------------------------------
# ==============================================================================


import argparse
import logging

import carla

try:
    import pygame
except ImportError:
    raise RuntimeError('无法导入 pygame，请确保已安装 pygame 包')

from control.keyboard import KeyboardControl
from core.hud import HUD
from core.world import World


# ==============================================================================
# -- game_loop() ---------------------------------------------------------------
# ==============================================================================


def game_loop(args):
    pygame.init()
    pygame.font.init()
    world = None
    original_settings = None
    client = None

    try:
        display = pygame.display.set_mode(
            (args.width, args.height),
            pygame.HWSURFACE | pygame.DOUBLEBUF)
        pygame.display.set_caption('CARLA 手动控制')
        display.fill((0, 0, 0))
        pygame.display.flip()

        client = carla.Client(args.host, args.port)
        client.set_timeout(2.0)

        # client.load_world('Town04')

        sim_world = client.get_world()

        if args.sync:
            original_settings = sim_world.get_settings()
            settings = sim_world.get_settings()
            if not settings.synchronous_mode:
                settings.synchronous_mode = True
                settings.fixed_delta_seconds = 0.05
            sim_world.apply_settings(settings)

            traffic_manager = client.get_trafficmanager()
            traffic_manager.set_synchronous_mode(True)

        if args.autopilot and not sim_world.get_settings().synchronous_mode:
            print("警告：当前处于异步模式，可能会导致交通仿真出现问题")

        hud = HUD(args.width, args.height)
        world = World(sim_world, hud, args)
        controller = KeyboardControl(world, args.autopilot)

        if args.sync:
            sim_world.tick()
        else:
            sim_world.wait_for_tick()

        clock = pygame.time.Clock()
        while True:
            if args.sync:
                sim_world.tick()
            clock.tick_busy_loop(60)
            vehicles = sim_world.get_actors().filter('vehicle.*')
            if args.debug and vehicles:
                vehicle = vehicles[0]
                location = vehicle.get_location()
                print(location)

            if controller.parse_events(client, world, clock, args.sync):
                return
            world.tick(clock)
            world.render(display)
            pygame.display.flip()

    finally:

        if original_settings:
            sim_world.apply_settings(original_settings)

        if (world and world.recording_enabled):
            client.stop_recorder()

        if world is not None:
            world.destroy()

        pygame.quit()


# ==============================================================================
# -- main() --------------------------------------------------------------------
# ==============================================================================


def main():
    argparser = argparse.ArgumentParser(
        description='CARLA 手动控制 客户端')
    argparser.add_argument(
        '-v', '--verbose',
        action='store_true',
        dest='debug',
        help='输出调试信息')
    argparser.add_argument(
        '--host',
        metavar='H',
        default='127.0.0.1',
        help='主机服务器 IP（默认：127.0.0.1）')
    argparser.add_argument(
        '-p', '--port',
        metavar='P',
        default=2000,
        type=int,
        help='TCP 端口（默认：2000）')
    argparser.add_argument(
        '-a', '--autopilot',
        action='store_true',
        help='启用自动驾驶')
    argparser.add_argument(
        '--res',
        metavar='WIDTHxHEIGHT',
        default='1280x720',
        help='窗口分辨率（默认：1280x720）')
    argparser.add_argument(
        '--filter',
        metavar='PATTERN',
        default='vehicle.*',
        help='actor 过滤（默认："vehicle.*"）')
    argparser.add_argument(
        '--generation',
        metavar='G',
        default='2',
        help='限制 actor 世代（可选值："1","2","All"，默认："2"）')
    argparser.add_argument(
        '--rolename',
        metavar='NAME',
        default='hero',
        help='actor 角色名（默认："hero"）')
    argparser.add_argument(
        '--gamma',
        default=2.2,
        type=float,
        help='相机伽马校正（默认：2.2）')
    argparser.add_argument(
        '--sync',
        action='store_true',
        help='启用同步模式执行')
    args = argparser.parse_args()

    args.width, args.height = [int(x) for x in args.res.split('x')]

    log_level = logging.DEBUG if args.debug else logging.INFO
    logging.basicConfig(format='%(levelname)s: %(message)s', level=log_level)

    logging.info('listening to server %s:%s', args.host, args.port)



    print(__doc__)

    try:

        game_loop(args)

    except KeyboardInterrupt:
        print('\n用户已取消。再见！')


if __name__ == '__main__':

    main()

