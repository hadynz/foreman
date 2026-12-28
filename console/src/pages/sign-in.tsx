import * as React from "react";
import { api, type Owner } from "../lib/api";
import { useRequest } from "../lib/use-request";
import { Shell } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Field } from "../components/fields";
import { Card } from "../components/ui/card";

export function SignIn({ notice, onSignedIn }: {
  notice?: string;  // why the person was sent here, when the Engine said so
  onSignedIn: (owner: Owner) => void;
}) {
  const [name, setName] = React.useState("");
  const [password, setPassword] = React.useState("");
  const signIn = useRequest(notice);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    signIn.run(async () => onSignedIn((await api.signIn(name, password)).owner));
  }

  return (
    <Shell title="Sign in" narrow>
      <Card className="p-4">
        <h1 className="text-lg font-semibold">Sign in</h1>
        <form onSubmit={submit} className="mt-4 space-y-4">
          <Field label="Name" hint="The name you chose when you claimed this factory." value={name}
                 onChange={(e) => setName(e.target.value)} required autoComplete="username" />
          <Field label="Password" hint="The password you chose with it." type="password" value={password}
                 onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
          {signIn.error && <Alert variant="destructive">{signIn.error}</Alert>}
          <Button type="submit" size="lg" className="w-full" busy={signIn.busy}>
            {signIn.busy ? "Signing in…" : "Sign in"}
          </Button>
        </form>
      </Card>
    </Shell>
  );
}
