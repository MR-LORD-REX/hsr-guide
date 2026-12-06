"use strict";

document.addEventListener("click", async (event) => {
  const link = event.target instanceof Element ? event.target.closest("a[download]") : null;
  if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const url = new URL(link.href, location.href);
  if (url.origin === location.origin || url.protocol === "blob:") return;
  event.preventDefault();
  if (link.dataset.downloading) return;
  link.dataset.downloading = "true";
  link.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(url.href);
    if (!response.ok) throw new Error("Download failed: " + response.status);
    const objectURL = URL.createObjectURL(await response.blob());
    const download = document.createElement("a");
    download.href = objectURL;
    download.download = link.download;
    document.body.append(download);
    download.click();
    download.remove();
    setTimeout(() => URL.revokeObjectURL(objectURL), 10000);
  } catch {
    location.assign(url.href);
  } finally {
    delete link.dataset.downloading;
    link.removeAttribute("aria-busy");
  }
});
