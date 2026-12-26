{{flutter_js}}
{{flutter_build_config}}

// Keep the renderer and any glyph fallback requests on the application origin.
_flutter.loader.load({
  config: {
    canvasKitBaseUrl: new URL("canvaskit/", document.baseURI).href,
    fontFallbackBaseUrl: new URL("fonts/", document.baseURI).href,
  },
});
