"""Check live TurtleBot3 inputs before starting navigation on the real robot."""

from time import monotonic

from nav_msgs.msg import Odometry
import rclpy
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan
from tf2_ros import Buffer, TransformException, TransformListener


def main():
    """Require recent, changing data on the real robot's clock."""
    rclpy.init()
    node = rclpy.create_node('check_navigation_inputs')
    buffer = Buffer()
    listener = TransformListener(buffer, node)
    samples = {}
    frames = {}

    def record(name, header):
        stamp = rclpy.time.Time.from_msg(header.stamp).nanoseconds
        previous, _ = samples.get(name, (0, False))
        samples[name] = (stamp, previous > 0 and stamp > previous)

    def on_scan(msg):
        frames['/scan'] = msg.header.frame_id
        if msg.ranges:
            record('/scan', msg.header)

    node.create_subscription(LaserScan, '/scan', on_scan, qos_profile_sensor_data)
    node.create_subscription(Odometry, '/odom', lambda msg: record('/odom', msg.header),
                             qos_profile_sensor_data)
    try:
        deadline = monotonic() + 20
        while monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.1)
            for frame in ('base_link', 'base_scan'):
                try:
                    tf = buffer.lookup_transform('odom', frame, rclpy.time.Time())
                except TransformException:
                    continue
                name = 'odom -> ' + frame
                if tf.header.stamp != frames.get(name):
                    frames[name] = tf.header.stamp
                    record(name, tf.header)
            now = node.get_clock().now().nanoseconds
            missing = []
            for name in ('/odom', '/scan', 'odom -> base_link', 'odom -> base_scan'):
                stamp, changing = samples.get(name, (0, False))
                if not changing or abs(now - stamp) > 10**9:
                    missing.append(name)
            if frames.get('/scan', 'base_scan') != 'base_scan':
                missing.append('/scan frame: ' + frames['/scan'])
            if not missing:
                print('OK: /odom, /scan, odom -> base_link, odom -> base_scan')
                return 0
        print('수신, 시간 동기화 또는 프레임 확인 필요:', ', '.join(missing))
        return 1
    finally:
        listener.unregister()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
