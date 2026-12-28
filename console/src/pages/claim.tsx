/* Claim: a fresh install has no owner. Whoever enters its setup code becomes the first one. */
import * as React from "react";
import { api, ApiError, type Owner } from "../lib/api";
import { useRequest } from "../lib/use-request";
import { Shell } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Field } from "../components/fields";
import { Card } from "../components/ui/card";

export function Claim({ onClaimed, onAlreadyClaimed }: {
  onClaimed: (owner: Owner) => void;
  onAlreadyClaimed: (message: string) => void;  // someone else got there first
}) {
  const [code, setCode] = React.useState("");
  const [name, setName] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [repeat, setRepeat] = React.useState("");
  const claim = useRequest();

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (password !== repeat) {
      claim.setError("The two passwords are not the same. Type the same password in both boxes.");
      return;
    }
    claim.run(async () => {
      try {
        onClaimed((await api.claim(code, name, password)).owner);
      } catch (e) {
        if (e instanceof ApiError && e.code === "already_claimed") onAlreadyClaimed(e.message);
        else throw e;
      }
    });
  }

  return (
    <Shell title="Claim" narrow>
      <Card className="p-4">
        <h1 className="text-lg font-semibold">Claim this factory</h1>
        <p className="mt-1 text-sm text-muted-foreground">The setup code is in the factory's log on the server.</p>
        <form onSubmit={submit} className="mt-4 space-y-4">
          <Field label="Setup code" hint="The one-time code a fresh install prints in its log. Three groups of four letters and digits."
                 value={code} onChange={(e) => setCode(e.target.value)} required
                 className="font-mono" autoComplete="off" autoCapitalize="characters" autoCorrect="off" spellCheck={false} />
          <Field label="Your name" hint="The name you will sign in with." value={name}
                 onChange={(e) => setName(e.target.value)} required autoComplete="username" />
          <Field label="Password" hint="At least ten characters." type="password" value={password}
                 onChange={(e) => setPassword(e.target.value)} required autoComplete="new-password" />
          <Field label="Repeat password" hint="The same password once more, to catch a slip of the keys." type="password"
                 value={repeat} onChange={(e) => setRepeat(e.target.value)} required autoComplete="new-password" />
          {claim.error && <Alert variant="destructive">{claim.error}</Alert>}
          <Button type="submit" size="lg" className="w-full" busy={claim.busy}>
            {claim.busy ? "Claiming…" : "Claim"}
          </Button>
        </form>
      </Card>
    </Shell>
  );
}
