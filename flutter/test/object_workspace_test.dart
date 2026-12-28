import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  late List<Data> requests;
  late List<Data> objects;
  Future<Data> request(Data message) async {
    if (message['action'] == 'open') {
      return {
        'explorer': <String, dynamic>{'workspace': true, 'modules': []},
      };
    }
    expect(message['action'], 'workspace');
    final command = message['request'] as Data;
    requests.add(command);
    Data? result;
    switch (command['op']) {
      case 'call':
      case 'invoke':
        if (!command.containsKey('approval')) {
          return {'ok': false, 'error': 'Approval required'};
        }
        final image = <String, dynamic>{
          'label': 'image${objects.length}',
          'type': 'PIL.Image.Image',
          'token': 'opaque${objects.length}',
        };
        objects.add(image);
        result = {
          ...image,
          'members': ['resize', 'save'],
          'preview': <String, dynamic>{
            'kind': 'image',
            'text': 'Image ${objects.length}',
          },
        };
      case 'reset':
        objects.clear();
      case 'release':
        objects.removeWhere((item) => item['token'] == command['token']);
    }
    return {
      'ok': true,
      'objects': [...objects],
      'result': ?result,
      if (command['op'] == 'source') 'source': 'from PIL import Image',
    };
  }

  Future<void> tap(WidgetTester tester, String name) async {
    final button = find.text(name).last;
    await tester.ensureVisible(button);
    await tester.pumpAndSettle();
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<void> start(WidgetTester tester) async {
    requests = [];
    objects = [];
    await tester.pumpWidget(Application(request: request));
    await tester.pumpAndSettle();
    if (find.byTooltip('Objects').evaluate().isNotEmpty) {
      await tester.tap(find.byTooltip('Objects'));
      await tester.pumpAndSettle();
    } else {
      await tap(tester, 'Objects');
    }
    await tap(tester, 'Try PIL.Image.new');
    await tap(tester, 'Review and run');
  }

  testWidgets(
    'no implicit approval, reuses the receiver, exports only on request',
    (tester) async {
      await start(tester);
      await tap(tester, 'Cancel');
      expect(requests, [
        {'op': 'list'},
      ]);
      await tap(tester, 'Review and run');
      await tap(tester, 'Use prior approval');
      expect(requests.last.containsKey('approval'), isFalse);
      expect(find.text('Approval required'), findsOneWidget);
      await tap(tester, 'Review and run');
      await tap(tester, 'Run once');
      expect(requests.last, {
        'op': 'call',
        'name': 'new',
        'module': 'PIL.Image',
        'args': [
          'RGB',
          [640, 480],
          'royalblue',
        ],
        'kwargs': {},
        'approval': 'once',
      });
      await tap(tester, 'resize');
      await tap(tester, 'Review and run');
      await tap(tester, 'Approve for session');
      expect(requests.last, {
        'op': 'invoke',
        'name': 'resize',
        'token': 'opaque0',
        'args': [
          [160, 120],
        ],
        'kwargs': {},
        'approval': 'session',
      });
      expect(find.text('Image 2'), findsOneWidget);
      await tester.tap(find.byTooltip('Export Python'));
      await tester.pumpAndSettle();
      expect(find.text('from PIL import Image'), findsOneWidget);
      await tap(tester, 'Close');
      await tap(tester, 'Release');
      await tap(tester, 'Release image1');
      expect(requests.last, {'op': 'release', 'token': 'opaque1'});
    },
  );

  testWidgets(
    'narrow layout, editable input errors and live reference arguments',
    (tester) async {
      tester.view.physicalSize = const Size(360, 640);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await start(tester);
      await tap(tester, 'Run once');
      final fields = find.byType(TextField);
      await tester.enterText(fields.first, 'PIL.Image.blend');
      await tester.enterText(fields.at(1), 'invalid');
      await tap(tester, 'Review and run');
      expect(find.textContaining('Use a JSON list'), findsOneWidget);
      expect(requests.length, 2);
      await tester.enterText(fields.at(1), '[]');
      await tap(tester, 'Append object');
      await tap(tester, 'image0 · PIL.Image.Image');
      await tap(tester, 'Review and run');
      await tap(tester, 'Run once');
      expect(requests.last['args'], [
        {r'$ref': 'opaque0'},
      ]);
    },
  );
}
