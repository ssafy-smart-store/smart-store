from glob import glob

from setuptools import find_packages, setup

package_name = 'store_robots'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/config', glob('config/*.yaml')),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools', 'pyyaml', 'numpy'],
    zip_safe=True,
    maintainer='dev',
    maintainer_email='dev@example.com',
    description='Smart store: SO-101 pick, Dobot unload action servers and Back HTTP gateway',
    license='MIT',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'so101_node = store_robots.so101_node:main',
            'dobot_node = store_robots.dobot_node:main',
            'gateway_node = store_robots.gateway_node:main',
            'dobot_teach = store_robots.teach:dobot_main',
            'dobot_calib = store_robots.dobot_calib:main',
        ],
    },
)
