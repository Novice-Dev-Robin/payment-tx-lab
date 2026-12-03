import Foundation
import Vision
import CryptoKit
let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
let directory = root.appendingPathComponent("evidence")
let files = FileManager.default.enumerator(at: directory, includingPropertiesForKeys:nil)!.allObjects.compactMap { $0 as? URL }.filter { $0.pathExtension == "png" }.sorted { $0.path < $1.path }
var results:[[String:Any]]=[]
for file in files {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["ko-KR","en-US"]
    request.usesLanguageCorrection = false
    try VNImageRequestHandler(url:file).perform([request])
    let text = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator:"\n")
    let sha = SHA256.hash(data:try Data(contentsOf:file)).map { String(format:"%02x",$0) }.joined()
    results.append(["file":String(file.path.dropFirst(root.path.count+1)),"text":text,"sha256":sha])
}
let data = try JSONSerialization.data(withJSONObject:results,options:[.prettyPrinted,.sortedKeys])
let output = root.appendingPathComponent(".tools/report/image-ocr.private.json")
try data.write(to:output)
try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:output.path)
print("OCR completed: \(results.count) images")
