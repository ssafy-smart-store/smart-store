"""Remove lidar returns from the robot and its fixed supports."""

from math import cos, hypot, isfinite, nan, sin

from rcl_interfaces.msg import ParameterDescriptor
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan


FOOTPRINT_EDGE_TOLERANCE_M = 1e-7  # Roundoff in float32 LaserScan coordinates.


def inside_footprint(x, y, edges):
    """Check whether a point is on or inside every counterclockwise edge."""
    return all(dx * (y - start_y) - dy * (x - start_x) >= -edge_tolerance
               for start_x, start_y, dx, dy, edge_tolerance in edges)


def footprint_edges(values):
    """Validate a convex polygon and return its counterclockwise edges."""
    if not values:
        return ()
    if len(values) < 6 or len(values) % 2 or not all(isfinite(value) for value in values):
        raise ValueError('footprint must contain at least three finite [x, y] pairs')
    vertices = list(zip(values[::2], values[1::2]))
    if len(set(vertices)) != len(vertices):
        raise ValueError('footprint must not repeat vertices')
    pairs = list(zip(vertices, vertices[1:] + vertices[:1]))
    twice_area = sum(x * next_y - y * next_x for (x, y), (next_x, next_y) in pairs)
    if not isfinite(twice_area) or twice_area == 0.0:
        raise ValueError('footprint must have a finite, nonzero area')
    if twice_area < 0.0:
        pairs = [(end, start) for start, end in pairs]
    deltas = ((x, y, next_x - x, next_y - y) for (x, y), (next_x, next_y) in pairs)
    edges = tuple((x, y, dx, dy, hypot(dx, dy) * FOOTPRINT_EDGE_TOLERANCE_M)
                  for x, y, dx, dy in deltas)
    if not all(inside_footprint(x, y, edges) for x, y in vertices):
        raise ValueError('footprint must be convex with vertices in perimeter order')
    return edges


def mask_pillars(scan, masks, footprint=()):
    """Invalidate beam endpoints inside the robot footprint or pillar circles."""
    has_intensities = len(scan.intensities) == len(scan.ranges)
    for index, distance in enumerate(scan.ranges):
        if not isfinite(distance) or not scan.range_min <= distance <= scan.range_max:
            continue
        angle = scan.angle_min + index * scan.angle_increment
        x = distance * cos(angle)
        y = distance * sin(angle)
        if ((footprint and inside_footprint(x, y, footprint))
                or any(hypot(x - cx, y - cy) <= radius for cx, cy, radius in masks)):
            scan.ranges[index] = nan
            if has_intensities:
                scan.intensities[index] = nan


class ScanPillarFilter(Node):
    """Publish a filtered LaserScan with the original beam layout."""

    def __init__(self):
        """Read the footprint and fixed masks, then connect the scan topics."""
        super().__init__('scan_pillar_filter')
        self._scan_frame = self.declare_parameter(
            'scan_frame', 'base_scan', ParameterDescriptor(read_only=True)).value
        footprint = self.declare_parameter(
            'footprint', None, ParameterDescriptor(read_only=True, dynamic_typing=True))
        if footprint.type_ not in (Parameter.Type.NOT_SET, Parameter.Type.DOUBLE_ARRAY):
            raise ValueError('footprint must be a list of decimal numbers')
        self._footprint = footprint_edges(footprint.value)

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
            f'{input_topic} -> {output_topic}: {len(self._footprint)} footprint vertices, '
            f'{len(self._masks)} pillar masks in {self._scan_frame}')
        if not (self._footprint or self._masks):
            self.get_logger().warning(
                'No footprint or pillar masks configured. Passing scans through.')

    def _on_scan(self, scan):
        if self._footprint or self._masks:
            if scan.header.frame_id == self._scan_frame:
                mask_pillars(scan, self._masks, self._footprint)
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
