import { Panel } from "../components/ui";

/** Planned modules. Each gets a real page when its task is approved; none shows invented data. */
export const FUTURE = [
  { id: "comm-lab", title: "Communication Lab", status: "Not implemented", text: "Act as Jaafar or Sfaroot, send commands and events, and inspect the messages the two robots really exchange.", needs: "MQTT transport between the robots" },
  { id: "broker", title: "MQTT Broker", status: "Not implemented", text: "Broker connection, client list and access rules.", needs: "Development broker decision (O-14)" },
  { id: "network", title: "Network Monitoring", status: "Not implemented", text: "Measured round-trip time, throughput and loss for each link. Local IPC has none of these, so nothing is shown.", needs: "A real network transport" },
  { id: "faults", title: "Network Fault Testing", status: "Not implemented", text: "Controlled delay, loss and disconnection.", needs: "Network Monitoring" },
  { id: "buffering", title: "Offline Buffering", status: "Not implemented", text: "Messages and files kept on the robot while a link is down.", needs: "Durable store" },
  { id: "sync", title: "Data Synchronization", status: "Not implemented", text: "File manifests, resumable transfer and integrity checks after recovery.", needs: "Offline Buffering" },
  { id: "semantic", title: "Semantic Communication", status: "Awaiting integration", text: "Compare bytes and usefulness of RGB, mask and feature modes on each link.", needs: "Sample outputs from the AI team (O-05)" },
  { id: "lifecycle", title: "Mission Lifecycle", status: "Not implemented", text: "Deploy, explore, rendezvous, dock and sync as one sortie.", needs: "Command handling and synchronisation" },
  { id: "map-2d", title: "2D Mapping", status: "Awaiting integration", text: "Occupancy map built from sensor data.", needs: "Mapping location decision (O-01)" },
  { id: "map-3d", title: "3D Mapping", status: "Awaiting integration", text: "Fused 3D semantic map from both robots.", needs: "2D Mapping and a depth camera" },
  { id: "cameras", title: "Live Cameras", status: "Awaiting integration", text: "Video from both robots.", needs: "Physical cameras or a physics simulator" },
  { id: "ros2", title: "ROS 2 Integration", status: "Not implemented", text: "Adapters between the robot agent and ROS 2 nodes.", needs: "An approved ROS 2 task" },
  { id: "cloud", title: "Cloud Integration", status: "Needs approval", text: "Optional archive and remote view. Never part of control or safety.", needs: "Owner approval" },
];

export function FutureModule({ module }: { module: (typeof FUTURE)[number] }) {
  return (
    <Panel title={module.title} className="future">
      <p className="unavailable">{module.status}</p>
      <p>{module.text}</p>
      <p>Waiting for: <b>{module.needs}</b></p>
    </Panel>
  );
}
