// On-demand USB iPad video. No audio, camera preview, recording file or network listener.
import Foundation
import AppKit
import Darwin
import AVFoundation
import CoreMediaIO
import UniformTypeIdentifiers
import VideoToolbox

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8)); exit(1)
}
var videoOutput = FileHandle.standardOutput
let packetLock = NSLock()
func packet(_ metadata: [String: Any], _ payload: Data = Data()) {
    packetLock.lock(); defer { packetLock.unlock() }
    guard let header = try? JSONSerialization.data(withJSONObject: metadata) else { return }
    var h = UInt32(header.count).bigEndian, b = UInt32(payload.count).bigEndian
    withUnsafeBytes(of: &h) { videoOutput.write(Data($0)) }
    videoOutput.write(header)
    withUnsafeBytes(of: &b) { videoOutput.write(Data($0)) }
    videoOutput.write(payload)
}
final class Stream: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate, AVAssetWriterDelegate {
    let session = AVCaptureSession()
    let queue = DispatchQueue(label: "pilot.video", qos: .utility)
    var writer: AVAssetWriter?
    var input: AVAssetWriterInput?
    var last = -Double.infinity
    var sourceSize: CMVideoDimensions?
    var width = 0, height = 0
    let fps = 15.0
    func start(_ id: String) {
        let auth = AVCaptureDevice.authorizationStatus(for: .video)
        if auth == .notDetermined {
            var answer: Bool?
            AVCaptureDevice.requestAccess(for: .video) { answer = $0 }
            let until = Date().addingTimeInterval(45)
            while answer == nil && Date() < until { RunLoop.current.run(until: Date().addingTimeInterval(0.1)) }
            guard answer == true else { fail("Allow Camera access for iPad Pilot Video on Kagami, then resume the viewer.") }
        } else if auth != .authorized {
            fail("Camera permission is required for the USB iPad capture source. Enable it in Kagami's Privacy & Security settings.")
        }

        var address = CMIOObjectPropertyAddress(mSelector: CMIOObjectPropertySelector(kCMIOHardwarePropertyAllowScreenCaptureDevices), mScope: CMIOObjectPropertyScope(kCMIOObjectPropertyScopeGlobal), mElement: 0)
        var allowed: UInt32 = 1
        guard CMIOObjectSetPropertyData(CMIOObjectID(kCMIOObjectSystemObject), &address, 0, nil, 4, &allowed) == 0 else { fail("USB video discovery unavailable.") }
        var selected: AVCaptureDevice?
        let until = Date().addingTimeInterval(10)
        repeat {
            selected = AVCaptureDevice.DiscoverySession(deviceTypes: [.external], mediaType: .muxed, position: .unspecified).devices.first { $0.uniqueID == id }
            if selected != nil { break }
            RunLoop.current.run(until: Date().addingTimeInterval(0.25))
        } while Date() < until
        guard let device = selected else { fail("Configured USB iPad video source is unavailable.") }
        do {
            session.beginConfiguration()
            // Supported presets vary by the USB screen source. Bound the encoder output too.
            if session.canSetSessionPreset(.hd1280x720) { session.sessionPreset = .hd1280x720 }
            else if session.canSetSessionPreset(.medium) { session.sessionPreset = .medium }
            let source = try AVCaptureDeviceInput(device: device)
            guard session.canAddInput(source) else { fail("Cannot attach USB video input.") }
            session.addInput(source)
            let output = AVCaptureVideoDataOutput()
            output.alwaysDiscardsLateVideoFrames = true
            output.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange]
            output.setSampleBufferDelegate(self, queue: queue)
            guard session.canAddOutput(output) else { fail("Cannot attach USB video output.") }
            session.addOutput(output)
            session.commitConfiguration()
            session.startRunning()
            packet(["kind": "started", "fps": fps])
        } catch { fail("USB video input requires permission or is unavailable: \(error.localizedDescription)") }
    }
    func captureOutput(_ output: AVCaptureOutput, didOutput sample: CMSampleBuffer, from connection: AVCaptureConnection) {
        let pts = CMSampleBufferGetPresentationTimeStamp(sample)
        guard pts.isNumeric, pts.seconds - last >= 1.0 / fps - 0.002,
              let format = CMSampleBufferGetFormatDescription(sample) else { return }
        last = pts.seconds
        let dimensions = CMVideoFormatDescriptionGetDimensions(format)
        if let old = sourceSize, old.width != dimensions.width || old.height != dimensions.height {
            fail("Screen dimensions changed; reconnect the live viewer.")
        }
        if writer == nil {
            sourceSize = dimensions
            let scale = min(1.0, 1280.0 / Double(max(dimensions.width, dimensions.height)))
            width = max(2, Int(Double(dimensions.width) * scale) / 2 * 2)
            height = max(2, Int(Double(dimensions.height) * scale) / 2 * 2)
            let w = AVAssetWriter(contentType: .mpeg4Movie)
            w.outputFileTypeProfile = .mpeg4AppleHLS
            w.preferredOutputSegmentInterval = CMTime(seconds: 1, preferredTimescale: 600)
            w.initialSegmentStartTime = pts
            w.delegate = self
            let settings: [String: Any] = [AVVideoCodecKey: AVVideoCodecType.h264,
                AVVideoWidthKey: width, AVVideoHeightKey: height,
                AVVideoEncoderSpecificationKey: [kVTVideoEncoderSpecification_RequireHardwareAcceleratedVideoEncoder as String: true],
                AVVideoCompressionPropertiesKey: [AVVideoAverageBitRateKey: 1_800_000,
                    AVVideoExpectedSourceFrameRateKey: 15, AVVideoMaxKeyFrameIntervalKey: 15,
                    AVVideoMaxKeyFrameIntervalDurationKey: 1, AVVideoAllowFrameReorderingKey: false,
                    AVVideoProfileLevelKey: AVVideoProfileLevelH264BaselineAutoLevel]]
            let i = AVAssetWriterInput(mediaType: .video, outputSettings: settings, sourceFormatHint: format)
            i.expectsMediaDataInRealTime = true
            guard w.canAdd(i) else { fail("Hardware H.264 encoder is unavailable.") }
            w.add(i)
            guard w.startWriting() else { fail("Cannot start H.264 encoding: \(w.error?.localizedDescription ?? "unknown error")") }
            w.startSession(atSourceTime: pts)
            input = i; writer = w
        }
        if input?.isReadyForMoreMediaData == true, input?.append(sample) != true {
            fail("Video encoder stopped: \(writer?.error?.localizedDescription ?? "unknown error")")
        }
    }
    func assetWriter(_ writer: AVAssetWriter, didOutputSegmentData data: Data, segmentType: AVAssetSegmentType, segmentReport: AVAssetSegmentReport?) {
        let duration = segmentReport?.trackReports.first(where: { $0.mediaType == .video })?.duration.seconds ?? 1
        packet(["kind": segmentType == .initialization ? "init" : "segment", "duration": duration.isFinite ? duration : 1,
                "width": width, "height": height], data)
    }
}
let args = CommandLine.arguments
if args.count != 5 { fail("Expected capture ID, socket, live marker and backend PID.") }
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let fd = socket(AF_UNIX, SOCK_STREAM, 0)
guard fd >= 0 else { fail("Cannot create private video channel.") }
var address = sockaddr_un()
address.sun_family = sa_family_t(AF_UNIX)
let path = Array(args[2].utf8CString)
guard path.count <= MemoryLayout.size(ofValue: address.sun_path) else { fail("Private socket path is too long.") }
withUnsafeMutableBytes(of: &address.sun_path) { raw in
    for index in path.indices { raw[index] = UInt8(bitPattern: path[index]) }
}
address.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
let connected = withUnsafePointer(to: &address) { pointer in
    pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size)) }
}
guard connected == 0 else { fail("Private video channel unavailable.") }
videoOutput = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
let life = DispatchSource.makeTimerSource(queue: .global(qos: .utility))
life.schedule(deadline: .now(), repeating: 1)
life.setEventHandler {
    if !FileManager.default.fileExists(atPath: args[3]) || kill(pid_t(args[4]) ?? 0, 0) != 0 { exit(0) }
}
life.resume()
let stream = Stream()
stream.start(args[1])
let watchdog = DispatchSource.makeTimerSource(queue: .global(qos: .utility))
watchdog.schedule(deadline: .now() + 20, repeating: 10)
watchdog.setEventHandler {
    if !stream.session.isRunning { fail("USB video capture stopped.") }
    if stream.writer == nil { fail("USB video produced no frames; check capture permission and the iPad connection.") }
}
watchdog.resume()
RunLoop.current.run()
