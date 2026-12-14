# ATHAR — Project Master

Living project context. Derived from the owner's brief v3.0
([PROJECT_BRIEF_v3.md](PROJECT_BRIEF_v3.md), frozen; cited below as §n).
If this document and the brief differ, the difference must be recorded in
[DECISIONS.md](DECISIONS.md); otherwise the brief wins.

Last updated: 2026-12-14 (P0).

## 1. Identity

| Item | Value |
|---|---|
| Name | ATHAR — أثر |
| Working title | Bandwidth-Efficient Cooperative Disaster Response Robotics Using Semantic Communication and 3D Semantic Mapping |
| Main robot | Jaafar — جعفر — `R01`, ROS namespace `/jaafar` |
| Secondary robot | Sfaroot — سفروت — `R02`, ROS namespace `/sfaroot` |
| Institution | MTI University, Faculty of Engineering, Communications Engineering |
| Team | Five members; owner role: system integration, networking, cloud, engineering review |
| Competition (external milestone) | April 2027 — **competition name, rules and dates not yet supplied** |
| Graduation delivery (external milestone) | May 2027 |
| Domain | Civilian disaster response, hazardous inspection, search and rescue only |

## 2. Problem and proposed solution (§3, §4)

Responders lack reliable information from damaged buildings: narrow access, uneven ground, weak
wireless, no GPS, poor visibility, missing maps, and high bandwidth demand from raw video.

Jaafar carries Sfaroot, deploys it where a smaller robot or extra coverage is needed, coordinates
the joint exploration, recovers and powers it down, then continues the mission. The output is
environmental information and semantic maps for human operators.

**Contribution 1 (primary):** semantic communication — send task-relevant semantic information
while preserving the geometry and pose that mapping needs.
**Contribution 2:** cooperative exploration with autonomous recovery of a detachable rover.
Both are hypotheses until evaluated experimentally (§30).

### Claims we do not make
That ATHAR can enter every collapsed building, find fully buried victims, judge structural
safety, guarantee rescue, penetrate all rubble by Wi-Fi, produce 3D maps from semantic masks
alone or from 2D LiDAR alone, or that semantic masks are always smaller than compressed RGB.

## 3. Confirmed progress (§5)

| Item | Status | Evidence |
|---|---|---|
| SCTNet-S (ADE20K pretrained) inference on Colab Tesla T4: masks, overlays, class IDs, area percentages | Confirmed | Reported by the AI team; artifacts **not yet in this repository** |
| Everything else (hardware, ROS 2, SLAM, networking, cloud, codec, docking, navigation) | Proposed | None |

## 4. Scope and ownership (§6)

| Area | Owner |
|---|---|
| Dataset, segmentation model, training, accuracy, learned features, semantic codec, optimisation and export | AI team (external dependency) |
| Architecture, simulation, firmware, ROS 2, navigation, SLAM integration, networking, buffering, semantic **transport**, cloud, DevOps, dashboard, monitoring, security, tests, documentation | This repository's engineering work |
| Task discussion, approval and assignment | Owner |
| Purchasing, construction, wiring, physical tests, final engineering approval | Human team |
| Backend and dashboard interfaces | Shared; responsible team members **not yet named** |

## 5. Robots (§7, §8) — all Proposed

| | Jaafar R01 | Sfaroot R02 |
|---|---|---|
| Role | Mission authority, local broker, aggregator, uplink gateway, docking host | Scout: executes assignments, protects itself, returns and docks |
| Compute | Raspberry Pi 5, 8 GB preferred, to be benchmarked | Open — [DECISIONS.md](DECISIONS.md) O-03 |
| Low level | ESP32 | ESP32 |
| Motion | Six-wheel skid-steer, six geared motors with encoders | Compact wheeled or tracked, two or more motors |
| Sensing | RGB-D candidate, optional 2D LiDAR, IMU | Camera, IMU, encoders, distance sensors |
| Safety | Independent physical emergency stop | Independent motor disable, watchdog, local obstacle protection |
| Special | Lift, mechanical lock, dock interface | Wake-up and power-latch interface |

## 6. Principles that shape the design

1. **Safety is local.** Each ESP32 stops its motors on its own when commands stop arriving.
   Nothing above it is trusted for safety.
2. **The local system works with no Internet.** Ground station and cloud are optional consumers.
3. **Explicit state machines** with guards, timeouts, bounded retries and fault states (§9).
4. **Two links, two policies.** Link 1 is Sfaroot–Jaafar; Link 2 is Jaafar–ground station or
   cloud. Bandwidth results are always reported per link (§16, §21).
5. **Data is classified, not just prioritised**: commands expire, telemetry is latest-only,
   events are durable, files are verified by checksum (§19).
6. **Provenance everywhere**: simulated, replayed and physical data are labelled at the source.

## 7. Research modes (§21)

| Mode | Payload | Our part | Dependency |
|---|---|---|---|
| A — conventional | Compressed RGB + depth + pose + metadata | All | None |
| B — semantic mask | Compressed class mask + class map + depth + pose + metadata | Serialisation, transport, measurement | AI-team masks |
| C — learned features | Compressed features + geometry + pose + metadata | Interface and transport only | AI-team trained encoder and decoder (does not exist yet) |

All modes carry the same depth and pose, and byte counts include geometry, metadata, fallback
images and retransmissions. RGB fallback is a policy within a mode, not a fourth mode.

## 8. Roadmap (§34, changed by D-17 to D-20)

Phases name areas of work, **not a schedule and not permission to start**. Development is software
first and task by task.

P0 foundation · P1 two-robot integration simulator · P2 local networking and commands · P3
buffering and synchronisation · P4 full lifecycle · P5 firmware · P6 mechanical, recovery and
power design · P7 ROS 2 and physics simulation · P8 localisation, navigation, exploration · P9
rendezvous and docking · P10 SLAM baseline · P11 AI interface and semantic transport · P12
adaptive communication and benchmarking · P13 dashboard, monitoring, security · P14 local
deployment, CI, automation (CI only, rest optional) · P15 AWS and cost (optional) · P16 physical integration and competition.

Priorities and dependencies are in [BACKLOG.md](BACKLOG.md); the MVP
definition is in [MVP.md](MVP.md).

## 9. Development environment (inspected 2026-12-14)

| Item | Found |
|---|---|
| Laptop | Windows 11, AMD Ryzen 7 260 (8 cores, 16 threads), x86-64, 15.3 GB RAM, 157 GB free |
| GPU | NVIDIA GeForce RTX 5050 Laptop, 8 GB; visible to Windows, CUDA library present in WSL |
| WSL2 | Ubuntu 24.04 x86-64, about 7 GB RAM assigned, Python 3.12.3; ROS 2, Gazebo, CMake, GCC and Node not found |
| Windows tools | Git 2.55, GitHub CLI 2.102, Python 3.12.10, VS Code, Docker 29.10 with Compose 5.8 |
| Not installed | Node, Terraform, AWS CLI, Mosquitto, PlatformIO, Arduino CLI |
| Docker engine | Installed but **not running** during inspection, so not tested |
| MacBook Air M1, Raspberry Pi | Not inspected |

Consequences:
- Ubuntu 24.04 matches ROS 2 Jazzy without a new OS install.
- The RTX 5050 is usable for future ground-station work, but the AI team's PyTorch 1.11 with
  CUDA 11.3 predates this GPU generation. Expect that environment to need CPU mode or a port to
  PyTorch 2.7+ with CUDA 12.8+. Not tested here.
- 7 GB in WSL is tight for Gazebo, ROS 2 and containers together; measure before P7.
- Development is x86-64 and the Raspberry Pi and M1 are ARM64, so anything compiled must be
  built for both.

## 10. References

| Reference | Use | Verified |
|---|---|---|
| Zhang, Guo, Zhu, Qiu, *A Semantic Communication System for Real-time 3D Reconstruction Tasks*, [arXiv:2412.01191](https://arxiv.org/abs/2412.01191) | Closest prior work. | Abstract only. It gives **no bandwidth-reduction figure**; full text must be read before we position our contribution |
| [SCTNet](https://github.com/xzz777/SCTNet) | AI baseline | README: MIT licence; SCTNet-S ADE20K mIoU 37.91 (single scale); ONNX export not mentioned |
| [ORB-SLAM3](https://doi.org/10.1109/TRO.2021.3075644) | SLAM candidate | Not yet reviewed |
| [ROS 2 Jazzy release](https://docs.ros.org/en/jazzy/Releases/Release-Jazzy-Jalisco.html) | Middleware candidate | Search summary only: Ubuntu 24.04 amd64 and arm64 Tier 1, supported to May 2029 |
| [Gazebo with ROS](https://gazebosim.org/docs/latest/ros_installation/) | Simulator candidate | Recommends Gazebo Harmonic with Jazzy |
| [AWS IoT Core limits](https://docs.aws.amazon.com/general/latest/gr/iot-core.html) | Cloud transport limit | 128 KB maximum MQTT payload |
| [PyTorch forum, RTX 5050 support](https://discuss.pytorch.org/t/rtx-5050-sm-120-support-timeline-when-in-stable-pytorch/224288) | GPU compatibility | Search summary only |
