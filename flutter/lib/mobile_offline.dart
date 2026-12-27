import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'application.dart';
import 'controls.dart';

const _channel = MethodChannel('org.hugapi.offline');

/// The packaged page is fixed at build time. Never connect or retry on failure.
Future<Data> localRequest(Data message) async {
  final body = utf8.encode(jsonEncode(message));
  if (body.length > 65536) {
    return {
      'error': 'Shorten this submission to fit the 64 KiB request limit.',
    };
  }
  final result = await _channel.invokeMethod<Uint8List>('request', body);
  if (result == null || result.length > 1024 * 1024) {
    throw const FormatException('Invalid local reply');
  }
  return jsonDecode(utf8.decode(result)) as Data;
}

void main() => runApp(
  MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: hugTheme(Brightness.light),
    darkTheme: hugTheme(Brightness.dark),
    home: const Scaffold(
      body: SafeArea(
        child: ApplicationPage(request: localRequest, refreshOnResume: true),
      ),
    ),
  ),
);
