import { Setup } from "../components/setup";
import { type Signed } from "../components/shell";
import { VersionGroup } from "../components/version";

export function About({ signed }: { signed: Signed }) {
  return (
    <Setup page="About">
      <VersionGroup signed={signed} />
    </Setup>
  );
}
