import { execSync } from "node:child_process";

// The stack process is killed when tests end, so remove its labelled containers here.
export default function teardown() {
  const ids = execSync('docker ps -aq --filter "label=online-judge-e2e=1"').toString().split(/\s+/).filter(Boolean);
  if (ids.length) execSync(`docker rm -f -v ${ids.join(" ")}`);
}
