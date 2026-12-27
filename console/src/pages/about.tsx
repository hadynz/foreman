import { Setup } from "../components/setup";
import { type Signed } from "../components/shell";
import { VersionGroup } from "../components/version";

export function About({ signed }: { signed: Signed }) {
  return (
    <Setup page="About" lead="The version of Foreman that is running, and whether a newer one is available.">
      <VersionGroup signed={signed} />
    </Setup>
  );
}
