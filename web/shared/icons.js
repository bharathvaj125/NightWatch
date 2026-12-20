// NightProof's own line icons (24 x 24, 2 px stroke). Used as inline SVG in the pages and drawn on map markers.
export const PATHS = {
  truck: "M2 6h12v10H2zM14 10h4l4 3.5V16h-8M5 18a2 2 0 1 0 4 0a2 2 0 1 0-4 0M15.5 18a2 2 0 1 0 4 0a2 2 0 1 0-4 0",
  hump: "M2 17h4c2.5 0 3-8 6-8s3.5 8 6 8h4", pothole: "M2 12h4l2 5 3-2 2 3 3-3 2-3h4",
  surface: "M2 9c2-2.5 3-2.5 5 0s3 2.5 5 0 3-2.5 5 0 3 2.5 5 0M2 16c2-2.5 3-2.5 5 0s3 2.5 5 0 3-2.5 5 0 3 2.5 5 0",
  tape: "M2 8h20v8H2zM8 8l-3 8M14 8l-3 8M20 8l-3 8", block: "M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0M7.5 12h9",
  sign: "M12 3l9.5 17h-19zM12 10v4.5M12 17v.01", dot: "M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0",
  pin: "M12 21.5s-7-6.4-7-11.5a7 7 0 0 1 14 0c0 5.1-7 11.5-7 11.5zM9.5 10a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM9 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0", navigate: "M3 11l18-8-8 18-2-8z",
  moon: "M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z", rain: "M7 14a4.5 4.5 0 1 1 1-8.9A6 6 0 0 1 19 8a3.2 3.2 0 0 1-1 6M8 17l-1 3M12.5 17l-1 3M17 17l-1 3",
  list: "M4 6v.01M4 12v.01M4 18v.01M9 6h11M9 12h11M9 18h11", gauge: "M4 18a9 9 0 1 1 16 0M12 14l4-5",
  camera: "M3 8h4l2-3h6l2 3h4v11H3zM8.5 13a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0-7 0", video: "M3 6h12v12H3zM15 10.5l6-3v9l-6-3",
  chat: "M4 5h16v11H9.5L5 20v-4H4z", check: "M4 12.5l5 5L20 6.5", shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM8.5 12l2.5 2.5 4.5-5",
  search: "M4 10.5a6.5 6.5 0 1 0 13 0a6.5 6.5 0 1 0-13 0M15.5 15.5L21 21", phone: "M7 2h10v20H7zM11 18.5h2",
  user: "M8 8a4 4 0 1 0 8 0a4 4 0 1 0-8 0M4 21c0-4 3.5-6 8-6s8 2 8 6", x: "M5 5l14 14M19 5L5 19", play: "M7 4l13 8-13 8z", pause: "M8 5v14M16 5v14",
  replay: "M4 4v6h6M4.5 10a8 8 0 1 1-.5 4", torch: "M8 2h8v4l-2 3v13h-4V9L8 6zM12 13v2", vibrate: "M8 4h8v16H8zM4 8v8M20 8v8",
  speaker: "M4 9v6h4l5 4V5L8 9zM16.5 9a4 4 0 0 1 0 6M19 6.5a8 8 0 0 1 0 11", lock: "M5 11h14v10H5zM8 11V7.5a4 4 0 0 1 8 0V11",
  inbox: "M3 13l3-9h12l3 9v7H3zM3 13h5l1.5 3h5L16 13h5", info: "M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0M12 11v6M12 7.5v.01",
  signal: "M5 12a10 10 0 0 1 14 0M8 15.5a5.6 5.6 0 0 1 8 0M12 19v.01", road: "M8 3L4 21M16 3l4 18M12 4v3M12 10.5v3M12 17v3",
  map: "M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2zM9 4v14M15 6v14", flash: "M13 2L5 13.5h6L10 22l9-12h-6z", bus: "M5 4h14v13H5zM5 11h14M8 17v3M16 17v3M8 14v.01M16 14v.01",
  chevron: "M6 9l6 6 6-6",
};
export const icon = (name, size = 18) => `<svg class="ni" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${PATHS[name] || PATHS.dot}"/></svg>`;
// The mark: a number plate between two strips of truck tape.
export const logo = (size = 22) => `<svg class="ni logo-mark" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true"><rect width="24" height="24" rx="5.5" fill="#10161e"/>
  <path d="M4 5.6h4v2.6H4zM12 5.6h4v2.6h-4zM4 15.8h4v2.6H4zM12 15.8h4v2.6h-4z" fill="#ff4b3e"/><path d="M8 5.6h4v2.6H8zM16 5.6h4v2.6h-4zM8 15.8h4v2.6H8zM16 15.8h4v2.6h-4z" fill="#fff"/><rect x="7" y="10" width="10" height="4" rx=".8" fill="#ffc02e"/></svg>`;
export const KIND_NAME = { dark_vehicle: "truck", hump: "hump", pothole: "pothole", surface: "surface", tape_fail: "tape", obstruction: "block", missing_sign: "sign", damaged_road: "pothole", other: "dot" };
// Static pages write <i data-i="truck"></i> or <i data-i="logo"></i>.
for (const el of document.querySelectorAll("[data-i]")) el.innerHTML = el.dataset.i === "logo" ? logo(+el.dataset.size || 22) : icon(el.dataset.i, +el.dataset.size || 18);
