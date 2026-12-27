/* Which projects hold more than one repository. A ticket of such a project says which repository it works in: two
   repositories can each have an issue of the same number, so two tickets of one project can share a key. */
import * as React from "react";
import { api, type Project } from "./api";
import { useLoaded } from "./use-loaded";

const PROJECTS = ["projects"] as const;

/** Says of a project, by its id, whether it has several repositories. Until the projects are read, and if they
    cannot be, none does. */
export function useSeveralRepos(onSignedOut: () => void) {
  const projects = useLoaded(api.projects, onSignedOut, PROJECTS);
  return useManyRepos(projects.data?.projects);
}

export function useManyRepos(items: Project[] | undefined) {
  const several = React.useMemo(
    () => new Set((items ?? []).filter((project) => project.repos.length > 1).map((project) => project.id)),
    [items]);
  return React.useCallback((projectId: number | null | undefined) => projectId != null && several.has(projectId), [several]);
}

/** A repository's own name: what its code host calls it ("owner/name"), without the owner. */
export const repoName = (hostRef: string) => hostRef.split("/").at(-1) || hostRef;
