// Write a single-sheet Excel workbook as a small, uncompressed Open XML archive.
const encoder = new TextEncoder();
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

function zip(files) {
  const entries = [];
  const directory = [];
  let offset = 0;
  let directorySize = 0;
  for (const [path, content] of Object.entries(files)) {
    const name = encoder.encode(path);
    const bytes = encoder.encode(content);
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
  return new Blob([...entries, ...directory, end], {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  });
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

export function excelWorkbook(rows) {
  const sheetNs = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
  const officeRel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
  const packageRel = "http://schemas.openxmlformats.org/package/2006/relationships";
  const typeNs = "http://schemas.openxmlformats.org/package/2006/content-types";
  const declaration = '<?xml version="1.0" encoding="UTF-8"?>';
  const range = `A1:${columnName(rows[0].length - 1)}${rows.length}`;
  const data = rows.map((row, rowIndex) => {
    const number = rowIndex + 1;
    const cells = row.map((cell, index) => {
      if (cell === "") return "";
      const location = columnName(index) + number;
      if (typeof cell === "number") return `<c r="${location}"><v>${cell}</v></c>`;
      return `<c r="${location}" t="inlineStr"><is><t xml:space="preserve">${xmlText(cell)}</t></is></c>`;
    });
    return `<row r="${number}">${cells.join("")}</row>`;
  });
  const widths = [64, 22, 32, 30, 10, 28, 20, 32, 11, 25, 32, 36, 27, 24, 76, 80];
  const columns = widths.map((width, index) => `<col min="${index + 1}" max="${index + 1}" width="${width}" customWidth="1"/>`);
  return zip({
    "[Content_Types].xml": declaration + `<Types xmlns="${typeNs}">
      <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
      <Default Extension="xml" ContentType="application/xml"/>
      <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
      <Override PartName="/xl/worksheets/news.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
      </Types>`,
    "_rels/.rels": declaration + `<Relationships xmlns="${packageRel}"><Relationship Id="rId1" Type="${officeRel}/officeDocument" Target="xl/workbook.xml"/></Relationships>`,
    "xl/workbook.xml": declaration + `<workbook xmlns="${sheetNs}" xmlns:r="${officeRel}"><sheets><sheet name="Новости" sheetId="1" r:id="rId1"/></sheets></workbook>`,
    "xl/_rels/workbook.xml.rels": declaration + `<Relationships xmlns="${packageRel}"><Relationship Id="rId1" Type="${officeRel}/worksheet" Target="worksheets/news.xml"/></Relationships>`,
    "xl/worksheets/news.xml": declaration + `<worksheet xmlns="${sheetNs}"><dimension ref="${range}"/>
      <sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>
      <cols>${columns.join("")}</cols><sheetData>${data.join("")}</sheetData><autoFilter ref="${range}"/></worksheet>`,
  });
}

export function csvWorkbook(rows) {
  const body = rows.map((row) => row.map((cell) => {
    let value = String(cell);
    if (typeof cell === "string" && /^[\s\u0000-\u001f]*[=+@-]|^[\t\r\n]/.test(value)) value = "'" + value;
    return `"${value.replaceAll('"', '""')}"`;
  }).join(";")).join("\r\n");
  return new Blob(["\uFEFF", body], { type: "text/csv;charset=utf-8" });
}
