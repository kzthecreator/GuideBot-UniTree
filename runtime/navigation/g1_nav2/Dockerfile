FROM ros:humble-ros-base-jammy
SHELL ["/bin/bash", "-c"]
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ros-humble-navigation2 ros-humble-nav2-bringup \
    ros-humble-nav2-mppi-controller ros-humble-nav2-velocity-smoother \
    ros-humble-nav2-smoother ros-humble-slam-toolbox \
    ros-humble-pointcloud-to-laserscan ros-humble-rviz2 \
    ros-humble-rmw-cyclonedds-cpp ros-humble-sensor-msgs-py \
    ros-humble-message-filters ros-humble-tf-transformations \
    python3-numpy python3-scipy python3-yaml python3-colcon-common-extensions \
    && rm -rf /var/lib/apt/lists/*
ENV RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
ENV ROS_DOMAIN_ID=42
WORKDIR /work
ENTRYPOINT ["/ros_entrypoint.sh"]
CMD ["bash"]
