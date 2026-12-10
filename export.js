// Both downloads use the same uncompressed ZIP container for text and image files.
const encoder = new TextEncoder();
const XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const PACKAGE_REL = "http://schemas.openxmlformats.org/package/2006/relationships";
const XML = '<?xml version="1.0" encoding="UTF-8"?>';
const signatures = { file: 0x04034b50, directory: 0x02014b50, end: 0x06054b50 };
const crcTable = Uint32Array.from({ length: 256 }, (_, value) => {
  for (let bit = 0; bit < 8; bit++) value = (value >>> 1) ^ (value & 1 ? 0xedb88320 : 0);
  return value;
});

function crc32(bytes) {
  let checksum = 0xffffffff;
  for (const byte of bytes) checksum = (checksum >>> 8) ^ crcTable[(checksum ^ byte) & 255];
  return (checksum ^ 0xffffffff) >>> 0;
}

function header(size, signature, words, integers) {
  const buffer = new ArrayBuffer(size);
  const view = new DataView(buffer);
  view.setUint32(0, signature, true);
  for (const [offset, value] of words) view.setUint16(offset, value, true);
  for (const [offset, value] of integers) view.setUint32(offset, value, true);
  return buffer;
}

function zip(files, type) {
  const entries = [];
  const directory = [];
  let offset = 0;
  let directorySize = 0;
  for (const [path, content] of Object.entries(files)) {
    const name = encoder.encode(path);
    const bytes = typeof content === "string" ? encoder.encode(content) : content;
    const checksum = crc32(bytes);
    const file = header(30, signatures.file,
      [[4, 20], [12, 0x21], [26, name.length]], [[14, checksum], [18, bytes.length], [22, bytes.length]]);
    const record = header(46, signatures.directory, [[4, 20], [6, 20], [14, 0x21], [28, name.length]],
      [[16, checksum], [20, bytes.length], [24, bytes.length], [42, offset]]);
    entries.push(file, name, bytes);
    directory.push(record, name);
    offset += file.byteLength + name.length + bytes.length;
    directorySize += record.byteLength + name.length;
  }
  const count = Object.keys(files).length;
  const end = header(22, signatures.end, [[8, count], [10, count]], [[12, directorySize], [16, offset]]);
  return new Blob([...entries, ...directory, end], { type });
}

function relationships(entries) {
  return XML + `<Relationships xmlns="${PACKAGE_REL}">${entries.map(({ id, type, target, external }) =>
    `<Relationship Id="${id}" Type="${OFFICE_REL}/${type}" Target="${xmlText(target).replaceAll('"', "&quot;")}"${external ? ' TargetMode="External"' : ""}/>`
  ).join("")}</Relationships>`;
}

function pictureAnchor(picture, row, column, imageId, pictureId) {
  const emuPerPixel = 9525;
  const padding = 6 * emuPerPixel;
  const extent = `cx="${picture.width * emuPerPixel}" cy="${picture.height * emuPerPixel}"`;
  return `<xdr:oneCellAnchor><xdr:from><xdr:col>${column}</xdr:col><xdr:colOff>${padding}</xdr:colOff>
    <xdr:row>${row}</xdr:row><xdr:rowOff>${padding}</xdr:rowOff></xdr:from><xdr:ext ${extent}/>
    <xdr:pic><xdr:nvPicPr><xdr:cNvPr id="${pictureId}" name="Фото ${row}"/>
    <xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr></xdr:nvPicPr>
    <xdr:blipFill><a:blip r:embed="${imageId}"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>
    <xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext ${extent}/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr>
    </xdr:pic><xdr:clientData/></xdr:oneCellAnchor>`;
}

function xmlText(value) {
  return String(value).replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]/g, "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function columnName(index) {
  let name = "";
  for (let column = index + 1; column; column = Math.floor((column - 1) / 26)) {
    name = String.fromCharCode(65 + (column - 1) % 26) + name;
  }
  return name;
}

export function excelWorkbook(rows, pictures = new Map(), imageLinks = new Map()) {
  const sheetNs = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
  const typeNs = "http://schemas.openxmlformats.org/package/2006/content-types";
  const range = `A1:${columnName(rows[0].length - 1)}${rows.length}`;
  const pictureColumn = rows[0].length - 2;
  const sheetRelationships = [];
  const drawingRelationships = [];
  const imageIds = new Map();
  const anchors = [];
  const media = {};
  const links = [];
  for (const [row, url] of imageLinks) {
    const id = `rId${sheetRelationships.length + 1}`;
    sheetRelationships.push({ id, type: "hyperlink", target: url, external: true });
    links.push(`<hyperlink ref="${columnName(pictureColumn + 1)}${row + 1}" r:id="${id}"/>`);
  }
  for (const [row, picture] of pictures) {
    if (!imageIds.has(picture)) {
      const number = imageIds.size + 1;
      const id = `rId${number}`;
      const target = `../media/photo${number}.jpeg`;
      imageIds.set(picture, id);
      drawingRelationships.push({ id, type: "image", target });
      media[`xl/media/photo${number}.jpeg`] = picture.bytes;
    }
    anchors.push(pictureAnchor(picture, row, pictureColumn, imageIds.get(picture), anchors.length + 1));
  }
  const drawingId = anchors.length ? `rId${sheetRelationships.length + 1}` : "";
  if (drawingId) sheetRelationships.push({ id: drawingId, type: "drawing", target: "../drawings/photos.xml" });

  const data = rows.map((row, rowIndex) => {
    const number = rowIndex + 1;
    const cells = row.map((cell, index) => {
      if (cell === "") return "";
      const location = columnName(index) + number;
      if (typeof cell === "number") return `<c r="${location}"><v>${cell}</v></c>`;
      return `<c r="${location}" t="inlineStr"><is><t xml:space="preserve">${xmlText(cell)}</t></is></c>`;
    });
    const picture = pictures.get(rowIndex);
    const height = picture ? ` ht="${(picture.height + 12) * 0.75}" customHeight="1"` : "";
    return `<row r="${number}"${height}>${cells.join("")}</row>`;
  });
  const widths = [64, 22, 32, 30, 10, 28, 20, 32, 11, 25, 32, 36, 27, 24, 76, 80, 31, 15, 23, 24, 65];
  const columns = widths.map((width, index) => `<col min="${index + 1}" max="${index + 1}" width="${width}" customWidth="1"/>`);
  const files = {
    "[Content_Types].xml": XML + `<Types xmlns="${typeNs}">
      <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
      <Default Extension="xml" ContentType="application/xml"/>
      ${drawingId ? '<Default Extension="jpeg" ContentType="image/jpeg"/>' : ""}
      <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
      <Override PartName="/xl/worksheets/news.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
      ${drawingId ? '<Override PartName="/xl/drawings/photos.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>' : ""}
      </Types>`,
    "_rels/.rels": relationships([{ id: "rId1", type: "officeDocument", target: "xl/workbook.xml" }]),
    "xl/workbook.xml": XML + `<workbook xmlns="${sheetNs}" xmlns:r="${OFFICE_REL}"><sheets><sheet name="Новости" sheetId="1" r:id="rId1"/></sheets></workbook>`,
    "xl/_rels/workbook.xml.rels": relationships([{ id: "rId1", type: "worksheet", target: "worksheets/news.xml" }]),
    "xl/worksheets/news.xml": XML + `<worksheet xmlns="${sheetNs}" xmlns:r="${OFFICE_REL}"><dimension ref="${range}"/>
      <sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>
      <cols>${columns.join("")}</cols><sheetData>${data.join("")}</sheetData><autoFilter ref="${range}"/>
      ${links.length ? `<hyperlinks>${links.join("")}</hyperlinks>` : ""}
      ${drawingId ? `<drawing r:id="${drawingId}"/>` : ""}
      </worksheet>`,
  };
  if (sheetRelationships.length) files["xl/worksheets/_rels/news.xml.rels"] = relationships(sheetRelationships);
  if (drawingId) {
    files["xl/drawings/photos.xml"] = XML + `<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
      xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="${OFFICE_REL}">${anchors.join("")}</xdr:wsDr>`;
    files["xl/drawings/_rels/photos.xml.rels"] = relationships(drawingRelationships);
    Object.assign(files, media);
  }
  return zip(files, XLSX_TYPE);
}

function csvText(rows) {
  const body = rows.map((row) => row.map((cell) => {
    let value = String(cell);
    if (typeof cell === "string" && /^[\s\u0000-\u001f]*[=+@-]|^[\t\r\n]/.test(value)) value = "'" + value;
    return `"${value.replaceAll('"', '""')}"`;
  }).join(";")).join("\r\n");
  return "\uFEFF" + body;
}

export function csvWorkbook(rows) {
  return new Blob([csvText(rows)], { type: "text/csv;charset=utf-8" });
}

export function csvWithImages(rows, images) {
  return zip({ "news.csv": csvText(rows), ...Object.fromEntries(images) }, "application/zip");
}

async function excelPicture(blob) {
  const bitmap = await createImageBitmap(blob);
  try {
    const scale = Math.min(1, 150 / bitmap.width, 96 / bitmap.height);
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d", { alpha: false });
    context.fillStyle = "#fff";
    context.fillRect(0, 0, width, height);
    context.drawImage(bitmap, 0, 0, width, height);
    const jpeg = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.86));
    if (!jpeg) throw new Error("Не удалось подготовить изображение");
    return { bytes: new Uint8Array(await jpeg.arrayBuffer()), width, height };
  } finally {
    bitmap.close();
  }
}

export async function fetchExportImages(paths, excel) {
  const images = new Map();
  const uniquePaths = [...new Set(paths.filter(Boolean))];
  for (let offset = 0; offset < uniquePaths.length; offset += 8) {
    await Promise.all(uniquePaths.slice(offset, offset + 8).map(async (path) => {
      try {
        const response = await fetch(path, { signal: AbortSignal.timeout(10000) });
        if (!response.ok || response.headers.get("content-type")?.split(";")[0] !== "image/webp") return;
        const blob = await response.blob();
        const image = excel ? await excelPicture(blob) : new Uint8Array(await blob.arrayBuffer());
        images.set(path, image);
      } catch {
        // A missing image must not prevent the news table from being downloaded.
      }
    }));
  }
  return images;
}
