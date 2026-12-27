#if os(Android)
import ImageDecodeTransport
import IsolatedProcess

@_cdecl("isolated_helper_main")
public func runImageDecodeHelper() {
    ProcessIsolatedHelper.run(.imageDecode, prepare: PortableImageDecodeService.prepare, work: PortableImageDecodeService.answer)
}
#endif
