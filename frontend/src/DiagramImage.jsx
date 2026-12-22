import React, { useEffect, useState } from 'react';

// The image needs the session, so it is fetched instead of linked.
export function useDiagramImage(diagram, authFetch) {
  const [image, setImage] = useState(null);
  const id = diagram?.id;
  const version = diagram?.background_image_url;
  useEffect(() => {
    if (!version) return undefined;
    let url;
    let alive = true;
    authFetch(`/api/manual-topology/${id}/background`)
      .then((r) => (r.ok ? r.blob() : null))
      .then((blob) => {
        if (!blob || !alive) return;
        url = URL.createObjectURL(blob);
        setImage({ version, url });
      })
      .catch(() => {});
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, version]);
  return image?.version === version ? image?.url : null;
}

export function DiagramThumb({ diagram, authFetch }) {
  const url = useDiagramImage(diagram, authFetch);
  return url && <img src={url} alt="" className="w-full h-full object-cover" />;
}
