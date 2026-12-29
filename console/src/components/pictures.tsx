/* Pictures pasted into a text box. `usePasteImages` takes them off the clipboard and keeps each with the Engine
   as soon as it is pasted; `PictureStrip` shows them under the box, small, each with a cross that removes it, and
   a click on the picture opens it large in an overlay (`PictureOverlay`). `PictureGallery` is the same without
   the crosses, for pictures already sent. */
import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { XIcon } from "lucide-react";
import { api, ApiError, type Picture } from "../lib/api";
import { cn } from "../lib/utils";

/** The most pictures one text takes, and the biggest one: as the Engine holds them to. */
export const MOST_PICTURES = 6;
export const LARGEST_PICTURE = 5 * 1024 * 1024;
const KINDS = ["image/png", "image/jpeg", "image/gif", "image/webp"];

/** The pictures on the clipboard of a paste, or none. Pasted text is left to the box. */
export function pastedImages(event: React.ClipboardEvent): File[] {
  const found: File[] = [];
  for (const item of Array.from(event.clipboardData?.items ?? [])) {
    const file = item.kind === "file" && item.type.startsWith("image/") ? item.getAsFile() : null;
    if (file) found.push(file);
  }
  return found;
}

/** Take pictures off a paste into `pictures`. Where there are pictures the paste is taken over, so that the box
    does not also get the file's name; a paste of words only goes to the box as always. `setPictures` takes a
    function, so one store or a plain state can serve. `error` says why a picture was refused. */
export function usePasteImages(
  pictures: Picture[], setPictures: (change: (now: Picture[]) => Picture[]) => void, disabled = false,
) {
  const [uploading, setUploading] = React.useState(0);
  const [error, setError] = React.useState<string | null>(null);
  const count = React.useRef(pictures.length);
  count.current = pictures.length;
  const onPaste = (event: React.ClipboardEvent) => {
    const files = pastedImages(event);
    if (!files.length) return;
    event.preventDefault();
    if (disabled) return;
    setError(null);
    for (const file of files) {
      if (!KINDS.includes(file.type)) {
        setError("Paste a PNG, JPEG, GIF or WebP picture.");
      } else if (file.size > LARGEST_PICTURE) {
        setError("A picture can be at most 5 MB.");
      } else if (count.current >= MOST_PICTURES) {
        setError(`At most ${MOST_PICTURES} pictures go with one text.`);
      } else {
        count.current += 1;
        setUploading((n) => n + 1);
        api.uploadPicture(file).then(
          (picture) => setPictures((now) => [...now, picture]),
          (problem) => {
            count.current -= 1;
            setError(problem instanceof ApiError ? problem.message : "The picture was not saved. Try again.");
          },
        ).finally(() => setUploading((n) => n - 1));
      }
    }
  };
  // For a box that makes room for the pictures at its top: `data-pictures` turns that room on (index.css).
  const box = { onPaste, "data-pictures": pictures.length || uploading ? "" : undefined };
  return { onPaste, box, uploading, error, dismiss: () => setError(null) };
}

/** One picture opened large on black. A click anywhere, the cross or Escape closes it. */
export function PictureOverlay({ picture, onClose }: { picture: Picture; onClose: () => void }) {
  return (
    <DialogPrimitive.Root open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-[rgb(0_0_0/0.85)]" />
        <DialogPrimitive.Content
          aria-describedby={undefined} data-slot="picture-overlay" onClick={onClose}
          className="fixed inset-0 z-50 flex items-center justify-center p-4 outline-none">
          <DialogPrimitive.Title className="sr-only">{picture.name}</DialogPrimitive.Title>
          <DialogPrimitive.Close
            aria-label="Close the picture"
            className="absolute top-[max(0.75rem,env(safe-area-inset-top))] right-3 flex size-11 items-center justify-center rounded-full bg-[rgb(255_255_255/0.15)] text-[#fff] outline-none hover:bg-[rgb(255_255_255/0.25)] focus-visible:ring-[3px] focus-visible:ring-[rgb(255_255_255/0.6)]">
            <XIcon />
          </DialogPrimitive.Close>
          <img src={picture.url} alt={picture.name} className="max-h-full max-w-full object-contain" />
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

function Thumb({ picture, onOpen, onRemove, disabled }: {
  picture: Picture; onOpen: () => void; onRemove?: () => void; disabled?: boolean;
}) {
  return (
    <li className="relative" data-testid="picture">
      <button type="button" onClick={onOpen} aria-label={`Open ${picture.name}`} title={picture.name}
              className="block h-12 w-28 overflow-hidden rounded-md border border-border bg-muted outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
        <img src={picture.url} alt={picture.name} className="size-full object-cover" draggable={false} />
      </button>
      {onRemove && (
        <button type="button" onClick={onRemove} disabled={disabled} aria-label={`Remove ${picture.name}`} title="Remove"
                className="absolute top-1 right-1 flex size-5 items-center justify-center rounded-full bg-background/90 text-foreground shadow-sm outline-none after:absolute after:-inset-2 after:content-[''] hover:bg-background focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50">
          <XIcon className="size-3.5" aria-hidden />
        </button>
      )}
    </li>
  );
}

/** The pictures pasted into a box so far, each a wide, low rectangle with a cross on it, and a tile while one is on
    its way. It belongs inside the box's border, at its top. `className` places it: `pf-strip` lays it over the top
    of a box that has made room (a textarea given `box` from `usePasteImages`); with none it takes its own row. */
export function PictureStrip({ pictures, onRemove, uploading = 0, disabled, className }: {
  pictures: Picture[]; onRemove: (picture: Picture) => void; uploading?: number; disabled?: boolean; className?: string;
}) {
  const [open, setOpen] = React.useState<Picture | null>(null);
  if (!pictures.length && !uploading) return null;
  return (
    <div className={className} data-testid="pictures">
      <ul className="m-0 flex list-none flex-wrap gap-2 p-0" aria-label="Pasted pictures">
        {pictures.map((picture) => (
          <Thumb key={picture.id} picture={picture} disabled={disabled}
                 onOpen={() => setOpen(picture)} onRemove={() => onRemove(picture)} />
        ))}
        {uploading > 0 && (
          <li className="flex h-12 w-28 items-center justify-center rounded-md border border-dashed border-border text-xs text-muted-foreground"
              role="status">Saving…</li>
        )}
      </ul>
      {open && <PictureOverlay picture={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

/** Why a pasted picture was refused, under the box. Nothing when there is nothing to say. */
export function PasteError({ paste }: { paste: ReturnType<typeof usePasteImages> }) {
  if (!paste.error) return null;
  return (
    <p role="alert" className="mt-1 text-sm text-destructive">
      {paste.error} <button type="button" className="underline" onClick={paste.dismiss}>Dismiss</button>
    </p>
  );
}

/** Pictures already sent, small, each opening large on a click. Nothing without pictures. */
export function PictureGallery({ pictures, className }: { pictures?: Picture[]; className?: string }) {
  const [open, setOpen] = React.useState<Picture | null>(null);
  if (!pictures?.length) return null;
  return (
    <>
      <ul className={cn("m-0 flex list-none flex-wrap gap-2 p-0", className)} aria-label="Pictures">
        {pictures.map((picture) => <Thumb key={picture.id} picture={picture} onOpen={() => setOpen(picture)} />)}
      </ul>
      {open && <PictureOverlay picture={open} onClose={() => setOpen(null)} />}
    </>
  );
}

/** The ids of pictures, to send with the text they were pasted into. */
export const ids = (pictures: Picture[]) => pictures.map((p) => p.id);

/** The pictures of a Bench reply (`useBenchReply`), for the top of its box. */
export function ReplyPictures({ reply, paste, className }: {
  reply: { pictures: Picture[]; busy: boolean; setPictures: (change: (now: Picture[]) => Picture[]) => void };
  paste: ReturnType<typeof usePasteImages>; className?: string;
}) {
  return (
    <PictureStrip pictures={reply.pictures} uploading={paste.uploading} disabled={reply.busy} className={className}
                  onRemove={(gone) => reply.setPictures((now) => now.filter((p) => p.id !== gone.id))} />
  );
}
