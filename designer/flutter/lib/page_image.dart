part of 'pages.dart';

// This route owns its one decoded thumbnail. Closing it drops the image even
// if the request completed late. Never populate Flutter's shared ImageCache.
class _SavedImage extends StatefulWidget {
  const _SavedImage({
    required this.load,
    required this.path,
    required this.alt,
  });

  final Future<Data> Function() load;
  final String path, alt;

  @override
  State<_SavedImage> createState() => _SavedImageState();
}

class _SavedImageState extends State<_SavedImage> {
  ui.Image? image;
  String? error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    image?.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    const invalid =
        'Studio could not display this PNG. Check the saved image and try again.';
    final Data data;
    try {
      data = await widget.load();
    } catch (e) {
      if (mounted)
        setState(() => error = e is FormatException ? e.message : invalid);
      return;
    }
    if (!mounted) return;
    ui.ImmutableBuffer? buffer;
    ui.ImageDescriptor? descriptor;
    ui.Codec? codec;
    try {
      final width = data['width'],
          height = data['height'],
          encoded = data['rgba'];
      if (width is! int ||
          height is! int ||
          width < 1 ||
          width > 384 ||
          height < 1 ||
          height > 384 ||
          encoded is! String ||
          encoded.length > 768 * 1024) {
        throw const FormatException();
      }
      final bytes = base64Decode(encoded);
      if (bytes.length != width * height * 4) throw const FormatException();
      buffer = await ui.ImmutableBuffer.fromUint8List(bytes);
      descriptor = ui.ImageDescriptor.raw(
        buffer,
        width: width,
        height: height,
        pixelFormat: ui.PixelFormat.rgba8888,
      );
      codec = await descriptor.instantiateCodec();
      final frame = await codec.getNextFrame();
      if (!mounted) {
        frame.image.dispose();
        return;
      }
      setState(() => image = frame.image);
    } catch (_) {
      if (mounted) setState(() => error = invalid);
    } finally {
      codec?.dispose();
      descriptor?.dispose();
      buffer?.dispose();
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Saved image'),
    scrollable: true,
    content: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(widget.path),
        const SizedBox(height: 12),
        if (error != null)
          Semantics(liveRegion: true, child: Text(error!))
        else if (image == null)
          const LinearProgressIndicator(semanticsLabel: 'Loading local preview')
        else ...[
          Semantics(
            image: true,
            label: widget.alt.isEmpty ? 'Decorative image' : widget.alt,
            child: RawImage(image: image, fit: BoxFit.contain),
          ),
          const SizedBox(height: 12),
          Text(widget.alt.isEmpty ? 'Decorative image' : widget.alt),
        ],
      ],
    ),
    actions: [
      TextButton(
        autofocus: true,
        onPressed: () => Navigator.pop(context),
        child: const Text('Close preview'),
      ),
    ],
  );
}
