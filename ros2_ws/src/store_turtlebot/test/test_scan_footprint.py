"""Check the centered 30 cm square at the axes and corners."""

from math import isnan, pi

from sensor_msgs.msg import LaserScan

from store_turtlebot.scan_pillar_filter import footprint_edges, mask_pillars


def test_square_footprint():
    """Keep outside obstacles even when they are closer than an inside diagonal point."""
    edges = footprint_edges([0.15, 0.15, -0.15, 0.15, -0.15, -0.15, 0.15, -0.15])
    scan = LaserScan(
        angle_min=0.0, angle_increment=pi / 4, angle_max=7 * pi / 4,
        range_min=0.03, range_max=10.0,
        ranges=[0.15, 0.21, 0.151, 0.213, 0.14, 0.20, 0.15, 0.22],
        intensities=[1.0] * 8)
    original = scan.ranges[:]
    mask_pillars(scan, (), edges)

    for index in (0, 1, 4, 5, 6):
        assert isnan(scan.ranges[index])
        assert isnan(scan.intensities[index])
    for index in (2, 3, 7):
        assert scan.ranges[index] == original[index]
        assert scan.intensities[index] == 1.0
