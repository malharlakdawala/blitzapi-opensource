import React, { useState } from "react";

// Collapsible filter section (accordion). Shared by the People tab and the
// Companies / Company-Staff / Waterfall tabs so every filter panel collapses the same way.
export default function Sec({ title, note, children, open = false }) {
  const [isOpen, setIsOpen] = useState(open);
  return (
    <div className={"sec" + (isOpen ? " open" : "")}>
      <button type="button" className="secsum" onClick={() => setIsOpen((v) => !v)}>
        <span className="seccaret">▸</span>
        <span className="sectitle">{title}</span>
        {note ? <span className="secnote">{note}</span> : null}
      </button>
      <div className="secbody" hidden={!isOpen}>{children}</div>
    </div>
  );
}
