import CLoomHost
import Foundation
import PlatformServices

private let waitingLock = NSLock()
private var waiting: [(Bool) -> Void] = []
private var readers: [UInt32: () -> Void] = [:]
private var lastReader: UInt32 = 0

final class AndroidCapturePermissions: PlatformCapturePermissions {
    private func name(_ device: PlatformCaptureDevice) -> String {
        device == .audio ? "android.permission.RECORD_AUDIO" : "android.permission.CAMERA"
    }

    func status(of device: PlatformCaptureDevice) -> PlatformPermissionStatus {
        loom_android_permitted(name(device)) ? .granted : .undetermined
    }

    func request(_ device: PlatformCaptureDevice, completion: @escaping (Bool) -> Void) {
        guard status(of: device) != .granted else { return DispatchQueue.main.async { completion(true) } }
        let first = waitingLock.withLock { defer { waiting.append(completion) }; return waiting.isEmpty }
        guard first else { return }
        loom_android_permission_ask(name(device)) { granted in
            let answered = waitingLock.withLock { defer { waiting = [] }; return waiting }
            DispatchQueue.main.async { answered.forEach { $0(granted) } }
        }
    }
}

final class AndroidCaptureDevices: PlatformCaptureDevices {
    let microphones: [PlatformCaptureInput] = [HeadlessMicrophoneInput(uniqueID: "default")]
    let audioOutputs: [PlatformAudioOutput] = []
    let defaultAudioOutputID = ""

    func cameras(includingMuxed: Bool) -> [PlatformCaptureInput] { [] }
    func observeChanges(on queue: DispatchQueue, _ handler: @escaping () -> Void) -> PlatformObservation { PlatformBlockObservation {} }
    func observeSampleRates(of outputs: [PlatformAudioOutput], _ handler: @escaping () -> Void) -> PlatformObservation { PlatformBlockObservation {} }

    func startMicrophone(uniqueID: String?, on queue: DispatchQueue, _ handler: @escaping (PlatformMicrophoneEvent) -> Void) throws -> PlatformMicrophone {
        try AndroidMicrophone(queue: queue, handler: handler)
    }
}

private final class AndroidMicrophone: PlatformMicrophone {
    let sampleRate = 48000
    private let id: UInt32
    private let lock = NSLock()
    private var handler: ((PlatformMicrophoneEvent) -> Void)?

    init(queue: DispatchQueue, handler: @escaping (PlatformMicrophoneEvent) -> Void) throws {
        guard loom_android_permitted("android.permission.RECORD_AUDIO") else { throw PlatformMicrophoneError.denied }
        self.handler = handler
        id = waitingLock.withLock { lastReader += 1; return lastReader }
        let id = id
        waitingLock.withLock { readers[id] = { [weak self] in queue.async { self?.read() } } }
        guard loom_android_microphone_open(id, { id in waitingLock.withLock { readers[id] }?() }) == 0 else {
            waitingLock.withLock { readers[id] = nil }
            throw PlatformMicrophoneError.unavailable
        }
    }

    deinit { stop() }

    func stop() {
        guard lock.withLock({ defer { handler = nil }; return handler != nil }) else { return }
        loom_android_microphone_close(id)
        waitingLock.withLock { readers[id] = nil }
    }

    private func read() {
        var samples = [UInt8](repeating: 0, count: 9600), count = 0
        repeat {
            count = samples.withUnsafeMutableBufferPointer { loom_android_microphone_read(id, LoomAndroidSamples(data: $0.baseAddress!, length: $0.count)) }
            guard let handler = lock.withLock({ self.handler }), count != 0 else { return }
            if count < 0 {
                stop()
                handler(.lost)
            } else {
                handler(.sound(Array(samples.prefix(count))))
            }
        } while count > 0
    }
}
