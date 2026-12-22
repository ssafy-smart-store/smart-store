"""Remove lidar returns from fixed support pillars in the laser frame."""

from math import cos, hypot, isfinite, nan, sin

from rcl_interfaces.msg import ParameterDescriptor
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan


def mask_pillars(scan, masks):
    """Invalidate beams whose endpoints fall inside the pillar circles."""
    has_intensities = len(scan.intensities) == len(scan.ranges)
    for index, distance in enumerate(scan.ranges):
        if not isfinite(distance) or not scan.range_min <= distance <= scan.range_max:
            continue
        angle = scan.angle_min + index * scan.angle_increment
        x = distance * cos(angle)
        y = distance * sin(angle)
        if any(hypot(x - cx, y - cy) <= radius for cx, cy, radius in masks):
            scan.ranges[index] = nan
            if has_intensities:
                scan.intensities[index] = nan


class ScanPillarFilter(Node):
    """Publish a filtered LaserScan with the original beam layout."""

    def __init__(self):
        """Read the fixed masks and connect the scan topics."""
        super().__init__('scan_pillar_filter')
        self._scan_frame = self.declare_parameter(
            'scan_frame', 'base_scan', ParameterDescriptor(read_only=True)).value
        masks = self.declare_parameter(
            'pillar_masks', None,
            ParameterDescriptor(read_only=True, dynamic_typing=True))
        if masks.type_ not in (Parameter.Type.NOT_SET, Parameter.Type.DOUBLE_ARRAY):
            raise ValueError('pillar_masks must be a list of decimal numbers')
        values = masks.value or []
        if len(values) % 3 != 0 or not all(isfinite(value) for value in values):
            raise ValueError('pillar_masks must contain finite [x, y, radius] triples')
        self._masks = tuple(zip(values[::3], values[1::3], values[2::3]))
        if any(radius <= 0.0 for _, _, radius in self._masks):
            raise ValueError('Each pillar mask radius must be positive')

        input_topic = self.resolve_topic_name('scan')
        output_topic = self.resolve_topic_name('scan_filtered')
        if input_topic == output_topic:
            raise ValueError('The scan input and filtered output must use different topics')
        self._publisher = self.create_publisher(LaserScan, 'scan_filtered', 5)
        self._subscription = self.create_subscription(
            LaserScan, 'scan', self._on_scan, qos_profile_sensor_data)
        self.get_logger().info(
            f'{input_topic} -> {output_topic}: {len(self._masks)} masks in {self._scan_frame}')
        if not self._masks:
            self.get_logger().warning('No pillar masks configured. Passing scans through.')

    def _on_scan(self, scan):
        if self._masks:
            if scan.header.frame_id == self._scan_frame:
                mask_pillars(scan, self._masks)
            else:
                self.get_logger().warning(
                    f'Expected scan frame {self._scan_frame}, got {scan.header.frame_id}. '
                    'Passing scan through.',
                    throttle_duration_sec=5.0)
        self._publisher.publish(scan)


def main(args=None):
    """Run the scan filter until ROS shuts down."""
    rclpy.init(args=args)
    node = None
    try:
        node = ScanPillarFilter()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        rclpy.try_shutdown()
