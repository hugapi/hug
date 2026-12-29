import 'dart:convert';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  late List<Data> requests;
  late List<Data> objects;
  Data? preview;
  bool refuseDefaults = false;
  bool expired = false;
  bool failed = false;
  bool guarded = false;
  Future<Data> request(Data message) async {
    if (message['action'] == 'open') {
      return {
        'explorer': <String, dynamic>{'workspace': true, 'modules': []},
      };
    }
    expect(message['action'], 'workspace');
    final command = message['request'] as Data;
    requests.add(command);
    if (expired) {
      return {
        'ok': false,
        'error': 'Export completed Python.',
        'expired': true,
        'objects': [],
      };
    }
    if (failed &&
        {'source', 'function_options'}.contains(command['op']) &&
        command['prefix'] != true) {
      return {
        'ok': false,
        'error': 'A call failed.',
        'recoverable': true,
        if (guarded) 'guarded': true,
      };
    }
    Data? result;
    switch (command['op']) {
      case 'function_options':
        return {
          'ok': true,
          'objects': objects,
          'options': <String, dynamic>{
            'results': ['picture'],
            if (command['prefix'] == true) 'prefix': true,
            'revision': 'story',
            'projections': ['raw', 'image'],
            'inputs': [
              {
                'id': '1',
                'label': 'picture · argument 1',
                'type': 'str',
                'default': 'RGB',
              },
            ],
          },
        };
      case 'function_preview':
        if (refuseDefaults && command['require_inputs'] != true) {
          return {'ok': false, 'error': 'Default is too long.'};
        }
        return {
          'ok': true,
          'source': 'def make_picture(mode): ...',
          'digest': 'seen',
        };
      case 'save_function':
        return {'ok': true, 'saved': command['filename']};
      case 'describe':
        final name = command['name'];
        return {
          'ok': true,
          'objects': [...objects],
          'description': <String, dynamic>{
            'signature': name == 'crop' ? '(box=None)' : '',
            'doc': name == 'crop' ? 'Crop this region.' : '',
            'parameters': <Data>[
              if (name == 'getitem')
                for (final key in ['a', 'b'])
                  {
                    'name': key,
                    'kind': 'POSITIONAL_OR_KEYWORD',
                    'control': 'auto',
                    'required': true,
                  },
              if (name == 'save')
                {
                  'name': 'fp',
                  'kind': 'POSITIONAL_OR_KEYWORD',
                  'control': 'auto',
                  'required': true,
                },
              if (name == 'crop')
                {
                  'name': 'box',
                  'annotation': 'tuple | None',
                  'reference_types': ['tuple', 'NoneType'],
                  'kind': 'POSITIONAL_OR_KEYWORD',
                  'control': 'json',
                  'required': false,
                },
            ],
            'revision': name == 'getattr' ? 'read-1' : 'r1',
            'requires_once': name == 'save',
            'replay': name == 'save' ? 'consequential' : 'unknown',
            'has_grant': false,
          },
        };
      case 'call':
      case 'invoke':
        if (!command.containsKey('approval')) {
          return {'ok': false, 'error': 'Approval required'};
        }
        if (failed) {
          return {
            'ok': false,
            'error': 'TypeError. Inspect before continuing.',
          };
        }
        final image = <String, dynamic>{
          'label': command['label'] ?? 'image${objects.length}',
          'type': preview?['kind'] == 'table'
              ? 'pandas.DataFrame'
              : 'PIL.Image.Image',
          'token': 'opaque${objects.length}',
        };
        objects.add(image);
        result = {
          ...image,
          'members': preview?['kind'] == 'table'
              ? [
                  'copy',
                  'replace',
                  'update',
                  'describe',
                  'groupby',
                  'head',
                  'sort_values',
                ]
              : ['resize', 'save', 'paste', 'crop'],
          'preview':
              preview ??
              <String, dynamic>{
                'kind': 'image',
                'text': 'Image ${objects.length}',
              },
        };
      case 'inspect':
        result = {
          ...objects.singleWhere((obj) => obj['token'] == command['token']),
          'members': ['crop', 'save'],
          'preview':
              preview ??
              <String, dynamic>{'kind': 'image', 'text': 'Inspected'},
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
      if (command['op'] == 'history')
        'history': [
          if (failed)
            {
              'label': 'image1',
              'callable': 'image0.resize',
              'status': 'failed',
              'exception': 'TypeError',
              'replay': 'unknown',
            },
          {
            'label': 'image0',
            'callable': 'PIL.Image.new',
            'status': 'completed',
            'replay': 'review',
          },
        ],
      if (command['op'] == 'suggestions')
        'suggestions': [
          {
            'parameter': 'im',
            'type': 'Image',
            'tokens': ['opaque0'],
          },
        ],
      if (command['op'] == 'source') ...{
        'source': 'from PIL import Image',
        'digest': 'reviewed',
      },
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
    preview = null;
    refuseDefaults = false;
    expired = false;
    failed = false;
    guarded = false;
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

  testWidgets('workspace validation exposes one selectable live error', (
    tester,
  ) async {
    await start(tester);
    await tap(tester, 'Cancel');
    final target = find.byType(TextField).first;
    await tester.enterText(target, 'invalid');
    await tester.pumpAndSettle();
    await tap(tester, 'Load inputs');

    const message = 'Enter a module and callable, such as PIL.Image.new.';
    final error = find.text(message);
    expect(error, findsOneWidget);
    final announcement = kIsWeb ? find.bySemanticsLabel(message) : error;
    final node = tester.getSemantics(announcement);
    expect(
      node,
      isSemantics(
        isLiveRegion: true,
        label: kIsWeb ? message : null,
        value: kIsWeb ? null : message,
      ),
    );
    if (kIsWeb) {
      expect(
        find.ancestor(of: error, matching: find.byType(SelectionArea)),
        findsOneWidget,
      );
    }

    await tester.binding.setSurfaceSize(const Size(700, 600));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpAndSettle();
    expect(tester.getSemantics(announcement).id, node.id);

    await tester.enterText(target, 'operator.getitem');
    await tester.pumpAndSettle();
    await tap(tester, 'Load inputs');
    expect(error, findsNothing);
    expect(requests.last['op'], 'describe');
  });

  testWidgets('workspace drafts survive cancellation without autofill copies', (
    tester,
  ) async {
    await start(tester);
    await tap(tester, 'Cancel');
    final fields = find.byType(TextField);
    void checkAutofill() {
      expect(
        tester
            .widgetList<TextField>(fields)
            .map((field) => field.autofillHints),
        everyElement(isNull),
      );
    }

    checkAutofill();
    await tester.enterText(fields.first, 'operator.getitem');
    await tester.pumpAndSettle();
    await tap(tester, 'Load inputs');
    checkAutofill();
    await tester.enterText(fields.at(2), '[42]');
    await tap(tester, 'Edit as rows');
    checkAutofill();
    await tap(tester, 'Cancel');
    expect(tester.widget<TextField>(fields.at(2)).focusNode!.hasFocus, isTrue);

    Future<void> reset(String decision) async {
      await tester.tap(find.byTooltip('Manage session'));
      await tester.pumpAndSettle();
      await tap(tester, 'Reset workspace');
      await tap(tester, decision);
    }

    await reset('Cancel');
    expect(find.text('[42]'), findsOneWidget);
    expect(requests.last['op'], 'describe');
    await reset('Reset workspace');
    expect(requests.last['op'], 'reset');
    expect(fields, findsOneWidget);
    expect(tester.widget<TextField>(fields).controller!.text, isEmpty);
  });

  testWidgets('name and field suggestions only prepare an editable draft', (
    tester,
  ) async {
    await start(tester);
    await tap(tester, 'Cancel');
    await tester.binding.setSurfaceSize(const Size(375, 800));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpAndSettle();
    await tap(tester, 'Use image');
    expect(requests.last['op'], 'describe');
    await tap(tester, 'Review and run');
    await tap(tester, 'Run once');
    expect(requests.last['label'], 'image');
    expect(find.text('Use image_2'), findsOneWidget);
    final count = requests.length;
    await tester.tap(find.byTooltip('Read a field'));
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(
      tester.widget<TextField>(find.byType(TextField).last).focusNode!.hasFocus,
      isTrue,
    );
    expect(
      tester.widget<TextField>(find.byType(TextField).last).controller!.text,
      'size',
    );
    await tap(tester, 'Cancel');
    expect(requests.length, count + 1);
    expect(requests.last, {
      'op': 'describe',
      'module': 'builtins',
      'name': 'getattr',
    });
    await tester.tap(find.byTooltip('Read a field'));
    await tester.pumpAndSettle();
    expect(
      tester.widget<TextField>(find.byType(TextField).last).controller!.text,
      isEmpty,
    );
    await tap(tester, 'width');
    await tester.enterText(find.byType(TextField).last, 'height');
    expect(requests.length, count + 2);
    expect(requests.last['op'], 'describe');
    await tap(tester, 'Read once');
    expect(requests.last['args'].last, 'height');
    expect(requests.last['approval'], 'once');
  });

  testWidgets(
    'history, keyword suggestions and attribute approval are deliberate',
    (tester) async {
      await start(tester);
      await tap(tester, 'Run once');
      await tester.tap(find.byTooltip('Manage session'));
      await tester.pumpAndSettle();
      await tap(tester, 'Operation history');
      expect(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.text('PIL.Image.new'),
        ),
        findsOneWidget,
      );
      expect(find.text('Result · image0'), findsOneWidget);
      expect(find.text('Review Python export'), findsNothing);
      await tap(tester, 'Close');
      await tap(tester, 'paste');
      await tap(tester, 'Find matching objects');
      expect(requests.last, {
        'op': 'suggestions',
        'name': 'paste',
        'token': 'opaque0',
      });
      await tap(tester, 'Use image0 for im');
      await tap(tester, 'Review and run');
      expect(find.text('im = image0 · PIL.Image.Image'), findsOneWidget);
      await tap(tester, 'Run once');
      expect(requests.last['kwargs'], {
        'im': {r'$ref': 'opaque0'},
      });
      await tester.tap(find.byTooltip('Read a field'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).last, 'size');
      await tap(tester, 'Read once');
      expect(requests.last, {
        'op': 'call',
        'module': 'builtins',
        'name': 'getattr',
        'revision': 'read-1',
        'args': [
          {r'$ref': 'opaque1'},
          'size',
        ],
        'kwargs': {},
        'approval': 'once',
      });
    },
  );

  testWidgets(
    'no implicit approval, reuses the receiver, exports only on request',
    (tester) async {
      await start(tester);
      await tap(tester, 'Cancel');
      expect(requests.map((r) => r['op']), ['list', 'describe']);
      await tap(tester, 'Review and run');
      expect(find.text('Use prior approval'), findsNothing);
      expect(find.textContaining('Session approval covers'), findsOneWidget);
      expect(
        find.textContaining('private link'),
        kIsWeb ? findsOneWidget : findsNothing,
      );
      await tap(tester, 'Run once');
      expect(requests.last, {
        'op': 'call',
        'name': 'new',
        'revision': 'r1',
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
        'revision': 'r1',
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

  testWidgets('nested JSON overflow stops before review or dispatch', (
    tester,
  ) async {
    await start(tester);
    await tap(tester, 'Cancel');
    final before = requests.length;
    final fields = find.byType(TextField);
    for (final (args, kwargs) in [
      ('[{"values":[1e9999]}]', '{}'),
      ('[]', '{"values":[{"n":-1e9999}]}'),
    ]) {
      await tester.enterText(fields.at(1), args);
      await tester.enterText(fields.at(2), kwargs);
      await tap(tester, 'Review and run');
      expect(find.text('Use finite JSON numbers.'), findsOneWidget);
      expect(find.text('Run once'), findsNothing);
      expect(requests, hasLength(before));
    }

    await tester.enterText(fields.at(2), '{"values":[{"n":-1.5}]}');
    await tap(tester, 'Review and run');
    expect(
      find.textContaining('Keywords · {"values":[{"n":-1.5}]}'),
      findsOneWidget,
    );
    expect(requests, hasLength(before));
    await tap(tester, 'Run once');
    expect(requests, hasLength(before + 1));
    expect(requests.last['kwargs'], {
      'values': [
        {'n': -1.5},
      ],
    });
  });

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
      await tester.pumpAndSettle();
      await tap(tester, 'Load inputs');
      await tester.enterText(fields.at(1), '[1e9999]');
      await tap(tester, 'Review and run');
      expect(find.text('Use finite JSON numbers.'), findsOneWidget);
      expect(find.text('Review history'), findsNothing);
      await tester.enterText(fields.at(1), 'invalid');
      await tap(tester, 'Review and run');
      expect(find.textContaining('Use a JSON list'), findsOneWidget);
      expect(requests.length, 4);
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

  testWidgets(
    'reading a field and inspecting objects keep the method draft bound',
    (tester) async {
      await start(tester);
      await tap(tester, 'Run once');
      await tap(tester, 'crop');
      await tester.enterText(find.byType(TextField).first, '[0,1,20,30]');
      await tester.enterText(find.byType(TextField).at(1), 'detail');
      await tester.tap(find.byTooltip('Read a field'));
      await tester.pumpAndSettle();
      await tap(tester, 'size');
      await tap(tester, 'Read once');
      expect(requests.last['name'], 'getattr');
      expect(find.text('Image 2'), findsOneWidget);
      expect(find.text('image0.crop'), findsOneWidget);
      expect(
        find.text('Viewing image1. This call still uses image0.crop.'),
        findsOneWidget,
      );
      expect(find.text('detail'), findsOneWidget);
      await tap(tester, 'Find matching objects');
      expect(requests.last['token'], 'opaque0');
      await tap(tester, 'Close');
      await tap(tester, 'image0');
      await tap(tester, 'image1');
      expect(requests.last['op'], 'inspect');
      await tap(tester, 'Review and run');
      expect(find.text('Run image0.crop?'), findsOneWidget);
      expect(requests.where((r) => r['op'] == 'invoke'), isEmpty);
      await tap(tester, 'Run once');
      expect(requests.last, {
        'op': 'invoke',
        'name': 'crop',
        'token': 'opaque0',
        'revision': 'r1',
        'args': [
          [0, 1, 20, 30],
        ],
        'kwargs': {},
        'label': 'detail',
        'approval': 'once',
      });
    },
  );

  testWidgets('typed method, revision and one-time effect choices', (
    tester,
  ) async {
    await start(tester);
    await tap(tester, 'Run once');
    await tap(tester, 'save');
    expect(find.textContaining('Choose a destination'), findsOneWidget);
    await tester.enterText(find.byType(TextField).first, 'sample.png');
    await tap(tester, 'Review and run');
    expect(find.textContaining('overwrite an existing file'), findsOneWidget);
    expect(find.text('Approve for session'), findsNothing);
    await tap(tester, 'Cancel');
    await tap(tester, 'crop');
    expect(find.text('Crop this region.'), findsOneWidget);
    await tester.enterText(find.byType(TextField).first, '[0,1,20,30]');
    await tester.tap(find.byTooltip('Use an object for box'));
    await tester.pumpAndSettle();
    await tap(tester, 'image0 · PIL.Image.Image');
    expect(find.text('box = image0'), findsOneWidget);
    final advice = find.textContaining(
      'passes through unchanged as PIL.Image.Image',
    );
    expect(advice, findsOneWidget);
    await tap(tester, 'Review and run');
    expect(find.textContaining('declared tuple | None'), findsWidgets);
    await tap(tester, 'Cancel');
    await tester.tap(find.byTooltip('Remove box = image0'));
    await tester.pumpAndSettle();
    expect(find.text('[0,1,20,30]'), findsOneWidget);
    await tap(tester, 'Review and run');
    await tap(tester, 'Run once');
    expect(requests.last['args'], [
      [0, 1, 20, 30],
    ]);
    expect(requests.last['revision'], 'r1');
  });

  for (final width in [375.0, 1024.0]) {
    testWidgets('Edit and save a reviewed function at $width', (tester) async {
      tester.view.physicalSize = Size(width, 800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await start(tester);
      await tap(tester, 'Run once');
      if (width < 760) {
        await tester.tap(find.byTooltip('Save as function'));
        await tester.pumpAndSettle();
      } else {
        await tap(tester, 'Save as function');
      }
      await tester.enterText(find.byType(TextField).last, 'mode');
      await tap(tester, 'Preview function');
      expect(requests.last['parameters'], {'1': 'mode'});
      expect(find.text('def make_picture(mode): ...'), findsOneWidget);
      await tap(tester, 'Edit');
      await tap(tester, 'Preview function');
      await tester.enterText(find.byType(TextField).last, 'picture.py');
      await tap(tester, 'Save function');
      expect(requests.last, {
        'op': 'save_function',
        'digest': 'seen',
        'revision': 'story',
        'parameters': {'1': 'mode'},
        'filename': 'picture.py',
        'name': 'my_workflow',
        'result': 'picture',
        'projection': 'raw',
      });
      expect(find.text('Saved picture.py'), findsOneWidget);
      await tap(tester, 'Done');
      expect(requests.where((r) => r['op'] == 'call'), hasLength(1));
    });
  }

  testWidgets(
    'Changing default policy clears the last refusal without a request',
    (tester) async {
      await start(tester);
      refuseDefaults = true;
      await tap(tester, 'Run once');
      await tap(tester, 'Save as function');
      await tester.enterText(find.byType(TextField).last, 'mode');
      await tap(tester, 'Preview function');
      expect(find.text('Default is too long.'), findsOneWidget);
      final count = requests.length;
      await tap(tester, 'Require named inputs');
      expect(find.text('Default is too long.'), findsNothing);
      expect(requests, hasLength(count));
      await tap(tester, 'Preview function');
      await tap(tester, 'Save function');
      expect(requests.last['parameters'], {'1': 'mode'});
      expect(find.text('Copy test command'), findsNothing);
      final copied = <String>[];
      final messenger = tester.binding.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
        if (call.method == 'Clipboard.setData') {
          copied.add(call.arguments['text']);
        }
        return null;
      });
      addTearDown(
        () => messenger.setMockMethodCallHandler(SystemChannels.platform, null),
      );
      final saved = requests.length;
      await tap(tester, 'Copy Studio command');
      await tap(tester, 'Copy example command');
      expect(copied, [
        'hug design app.py:my_workflow',
        'hug example app.py:my_workflow --ui',
      ]);
      expect(requests, hasLength(saved));
    },
  );

  testWidgets('Omit named defaults from both review and save', (tester) async {
    await start(tester);
    await tap(tester, 'Run once');
    await tap(tester, 'Save as function');
    await tester.enterText(find.byType(TextField).last, 'mode');
    await tap(tester, 'Require named inputs');
    await tap(tester, 'Preview function');
    expect(requests.last['require_inputs'], isTrue);
    await tap(tester, 'Edit');
    await tap(tester, 'Preview function');
    await tap(tester, 'Save function');
    expect(requests.last['parameters'], {'1': 'mode'});
    expect(requests.last['require_inputs'], isTrue);
    expect(requests.last.containsKey('expected_json'), isFalse);
  });

  testWidgets(
    'save before failure needs confirmation and carries the choice through review',
    (tester) async {
      await start(tester);
      await tap(tester, 'Run once');
      failed = true;
      await tap(tester, 'Save as function');
      await tap(tester, 'Cancel');
      expect(requests.any((r) => r['prefix'] == true), isFalse);
      await tap(tester, 'Save as function');
      await tap(tester, 'Export before failure');
      expect(requests.last, {'op': 'function_options', 'prefix': true});
      expect(find.textContaining('Only steps before'), findsOneWidget);
      await tap(tester, 'Preview function');
      expect(requests.last['prefix'], isTrue);
      await tap(tester, 'Save function');
      expect(requests.last['op'], 'save_function');
      expect(requests.last['prefix'], isTrue);
      expect(requests.where((r) => r['op'] == 'call'), hasLength(1));
    },
  );

  testWidgets('A replay stop offers only the earlier operations', (
    tester,
  ) async {
    await start(tester);
    await tap(tester, 'Run once');
    failed = guarded = true;
    await tap(tester, 'Save as function');
    expect(find.textContaining('guarded operation'), findsOneWidget);
    expect(find.text('Export before failure'), findsNothing);
    await tap(tester, 'Cancel');
    expect(requests.any((r) => r['prefix'] == true), isFalse);
    await tap(tester, 'Save as function');
    await tap(tester, 'Use earlier steps');
    await tap(tester, 'Preview function');
    expect(requests.last['prefix'], isTrue);
    await tap(tester, 'Save function');
    expect(requests.last['prefix'], isTrue);
    expect(requests.where((r) => r['op'] == 'call'), hasLength(1));
  });

  testWidgets('Example expectations retain the authored JSON through review', (
    tester,
  ) async {
    await start(tester);
    await tap(tester, 'Run once');
    await tap(tester, 'Save as function');
    await tap(tester, 'Add a public example');
    await tester.enterText(find.byType(TextField).last, '9007199254740993');
    await tap(tester, 'Preview function');
    expect(requests.last['expected_json'], '9007199254740993');
    await tap(tester, 'Edit');
    expect(find.text('9007199254740993'), findsOneWidget);
    await tap(tester, 'Preview function');
    await tap(tester, 'Save function');
    expect(requests.last['expected_json'], '9007199254740993');
    expect(find.text('Copy test command'), findsOneWidget);
    expect(find.text('Copy example command'), findsNothing);
    const command = 'hug test app.py:my_workflow --interfaces --examples all';
    expect(find.text(command), findsOneWidget);
    final clipboard = <MethodCall>[];
    final messenger = tester.binding.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method.startsWith('Clipboard.')) {
        clipboard.add(call);
        if (clipboard.length > 1) throw PlatformException(code: 'denied');
      }
      return null;
    });
    addTearDown(
      () => messenger.setMockMethodCallHandler(SystemChannels.platform, null),
    );
    final count = requests.length;
    await tap(tester, 'Copy test command');
    expect(find.textContaining('Check the pasted command'), findsOneWidget);
    await tap(tester, 'Copy test command');
    expect(find.textContaining('Clipboard unavailable'), findsOneWidget);
    expect(find.text(command), findsOneWidget);
    expect(clipboard.map((c) => c.method), [
      'Clipboard.setData',
      'Clipboard.setData',
    ]);
    expect(clipboard.map((c) => c.arguments['text']), [command, command]);
    expect(requests, hasLength(count));
    expect(requests.where((r) => r['op'] == 'call'), hasLength(1));
  });

  testWidgets('save uses only reviewed digest and chosen filename', (
    tester,
  ) async {
    await start(tester);
    await tap(tester, 'Run once');
    await tap(tester, 'Export Python');
    await tester.enterText(find.byType(TextField).last, 'example.py');
    await tap(tester, 'Save Python');
    expect(requests.last, {
      'op': 'save',
      'filename': 'example.py',
      'digest': 'reviewed',
    });
  });

  testWidgets('earlier steps require separate review and a matching save', (
    tester,
  ) async {
    await start(tester);
    expect(find.textContaining('Effects unknown'), findsOneWidget);
    await tap(tester, 'Run once');
    failed = true;
    await tester.tap(find.byTooltip('Manage session'));
    await tester.pumpAndSettle();
    await tap(tester, 'Operation history');
    expect(find.text('failed · TypeError · Effects unknown'), findsOneWidget);
    await tap(tester, 'Close');
    await tap(tester, 'Export Python');
    await tap(tester, 'Cancel');
    expect(requests.last, {'op': 'source'});
    expect(requests.where((request) => request['prefix'] == true), isEmpty);
    await tap(tester, 'Export Python');
    await tap(tester, 'Export before failure');
    expect(requests.last, {'op': 'source', 'prefix': true});
    expect(find.text('Python before failure'), findsOneWidget);
    await tap(tester, 'Save Python');
    expect(requests.last, {
      'op': 'save',
      'prefix': true,
      'filename': 'before_failure.py',
      'digest': 'reviewed',
    });
    expect(requests.where((request) => request['op'] == 'call'), hasLength(1));
  });

  testWidgets(
    'keyboard recovery reviews a failure without discarding or retrying the draft',
    (tester) async {
      await start(tester);
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpAndSettle();
      await tap(tester, 'Run once');
      await tap(tester, 'resize');
      final fields = find.byType(TextField);
      await tester.enterText(fields.first, '[[0, 4]]');
      await tester.enterText(fields.at(2), 'thumbnail');
      failed = true;
      await tap(tester, 'Review and run');
      await tap(tester, 'Run once');
      expect(find.textContaining('TypeError.'), findsOneWidget);
      expect(find.text('Review history').hitTestable(), findsOneWidget);
      expect(find.text('Review Python export'), findsNothing);
      Future<void> key(LogicalKeyboardKey key) async {
        await tester.sendKeyEvent(key);
        await tester.pumpAndSettle();
      }

      await key(LogicalKeyboardKey.enter);
      expect(requests.last, {'op': 'history'});
      expect(find.text('Attempted name · image1'), findsOneWidget);
      expect(find.text('failed · TypeError · Effects unknown'), findsOneWidget);
      await key(LogicalKeyboardKey.tab);
      await key(LogicalKeyboardKey.enter);
      expect(requests.last, {'op': 'source'});
      expect(find.text('Export earlier steps?'), findsOneWidget);
      await key(LogicalKeyboardKey.enter);
      expect(find.text('Export earlier steps?'), findsNothing);
      expect(find.text('thumbnail'), findsOneWidget);
      expect(find.text('[[0, 4]]'), findsOneWidget);
      expect(requests.where((r) => r['op'] == 'invoke'), hasLength(1));
      expect(requests.any((r) => r['prefix'] == true), isFalse);
    },
  );

  testWidgets(
    'worker loss clears the image and pending receiver without replay',
    (tester) async {
      await start(tester);
      await tap(tester, 'Run once');
      await tap(tester, 'resize');
      await tap(tester, 'Review and run');
      expired = true;
      await tap(tester, 'Run once');
      expect(find.text('Export completed Python.'), findsOneWidget);
      expect(find.textContaining('image0'), findsNothing);
      expect(find.text('Release'), findsNothing);
      expect(find.text('Review and run'), findsNothing);
      expect(requests.where((r) => r['op'] == 'invoke'), hasLength(1));
    },
  );

  testWidgets('a stale grant never retries or silently reapproves', (
    tester,
  ) async {
    await start(tester);
    await tap(tester, 'Approve for session');
    await tap(tester, 'Run · Approved for session');
    expect(requests.last.containsKey('approval'), isFalse);
    expect(requests.where((r) => r['op'] == 'call').length, 2);
    expect(find.text('Approval required'), findsOneWidget);
    expect(find.text('Review and run'), findsOneWidget);
  });

  for (final kind in ['iterator', 'bytes']) {
    testWidgets('explicit approval for $kind conversion', (tester) async {
      await start(tester);
      preview = {'kind': kind, 'text': 'Bounded preview'};
      await tap(tester, 'Run once');
      final action = kind == 'iterator' ? 'Take next 20' : 'UTF-8';
      await tap(tester, action);
      await tap(tester, 'Cancel');
      expect(requests.last['op'], 'call');
      await tap(tester, action);
      await tap(tester, 'Run once');
      expect(requests.last, {
        'approval': 'once',
        'token': 'opaque0',
        if (kind == 'iterator') ...{
          'op': 'take',
          'limit': 20,
        } else ...{
          'op': 'decode',
          'encoding': 'utf-8',
        },
      });
    });
  }
  testWidgets(
    'successful save returns None and offers inspection without replay',
    (tester) async {
      await start(tester);
      await tap(tester, 'Run once');
      await tap(tester, 'save');
      await tester.enterText(find.byType(TextField).first, 'sample.png');
      await tap(tester, 'Review and run');
      await tap(tester, 'Cancel');
      expect(requests.last['op'], 'describe');
      await tap(tester, 'Review and run');
      preview = {'kind': 'none', 'text': 'None'};
      await tap(tester, 'Run once');
      expect(requests.last['args'], ['sample.png']);
      expect(find.text('image0.save returned None.'), findsOneWidget);
      await tap(tester, 'Inspect image0');
      expect(requests.last, {'op': 'inspect', 'token': 'opaque0'});
      expect(requests.where((r) => r['op'] == 'invoke'), hasLength(1));
    },
  );

  testWidgets(
    'item selection binds the live object and waits for a reviewed key',
    (tester) async {
      await start(tester);
      preview = {
        'kind': 'table',
        'text': 'Sample',
        'columns': ['city'],
        'rows': [
          ['Salem'],
        ],
      };
      await tap(tester, 'Run once');
      expect(
        tester
            .widgetList<OutlinedButton>(find.byType(OutlinedButton))
            .map((button) => button.child)
            .whereType<Text>()
            .map((text) => text.data)
            .where((name) => name != 'Select item')
            .take(4),
        ['head', 'describe', 'sort_values', 'groupby'],
      );
      await tap(tester, 'Select item');
      expect(requests.last, {
        'op': 'describe',
        'module': 'operator',
        'name': 'getitem',
      });
      expect(find.text('a = image0'), findsOneWidget);
      await tap(tester, 'Review and run');
      expect(find.textContaining('Enter b'), findsOneWidget);
      expect(requests.last['op'], 'describe');
      await tester.enterText(find.byType(TextField).at(1), 'city');
      await tap(tester, 'Review and run');
      expect(
        find.textContaining('a = image0 · pandas.DataFrame'),
        findsOneWidget,
      );
      await tap(tester, 'Run once');
      expect(requests.last, {
        'op': 'call',
        'module': 'operator',
        'name': 'getitem',
        'args': [
          {r'$ref': 'opaque0'},
          'city',
        ],
        'kwargs': {},
        'revision': 'r1',
        'approval': 'once',
      });
    },
  );

  testWidgets(
    'Copy preview excludes unselected columns and does not run Python',
    (tester) async {
      String? copied;
      final messenger = tester.binding.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
        if (call.method == 'Clipboard.setData') copied = call.arguments['text'];
        return null;
      });
      addTearDown(
        () => messenger.setMockMethodCallHandler(SystemChannels.platform, null),
      );
      await start(tester);
      preview = {
        'kind': 'table',
        'text': 'One visible column',
        'columns': ['City'],
        'rows': [
          ['Portland'],
        ],
        'all_columns': ['City', 'Unselected'],
        'offset': 20,
        'count': 21,
      };
      await tap(tester, 'Run once');
      final count = requests.length;
      Future<void> open() async {
        await tester.tap(find.byTooltip('View preview data'));
        await tester.pumpAndSettle();
      }

      await open();
      await tap(tester, 'Close');
      expect(copied, isNull);
      await open();
      await tap(tester, 'Copy preview');
      expect(requests, hasLength(count));
      expect(jsonDecode(copied!), {
        'kind': 'table',
        'text': 'One visible column',
        'columns': ['City'],
        'rows': [
          ['Portland'],
        ],
        'offset': 20,
        'count': 21,
      });
    },
  );

  testWidgets('a wide page keeps headers and methods keyboard accessible', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 640);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await start(tester);
    preview = {
      'kind': 'table',
      'text': '20 rows',
      'columns': ['City', 'Region', 'Report', 'Status'],
      'rows': [
        for (var i = 0; i < 20; i++)
          ['North $i', 'Northwest', 'Fictional report $i', 'Ready'],
      ],
    };
    await tap(tester, 'Run once');
    final count = requests.length;
    Future<void> key(LogicalKeyboardKey key) async {
      await tester.sendKeyEvent(key);
      await tester.pumpAndSettle();
    }

    // Native SelectableText skips traversal by default. Chromium's
    // selection areas need an explicit traversal boundary.
    expect(
      find.descendant(
        of: find.byType(DataTable),
        matching: find.byType(ExcludeFocusTraversal),
      ),
      findsNWidgets(80),
    );
    final filter = find.text('Filter and choose columns');
    Focus.of(tester.element(filter)).requestFocus();
    await tester.pumpAndSettle();
    final search = tester.widget<EditableText>(find.byType(EditableText).last);
    final status = find.text('Status');
    final header = Focus.of(tester.element(status));
    for (var i = 0; i < 8 && !header.hasFocus; i++) {
      await key(LogicalKeyboardKey.tab);
    }
    expect(header.hasFocus, isTrue);
    expect(status.hitTestable(), findsOneWidget);
    await key(LogicalKeyboardKey.tab);
    expect(Focus.of(tester.element(find.text('Select item'))).hasFocus, isTrue);
    await key(LogicalKeyboardKey.tab);
    expect(search.focusNode.hasFocus, isTrue);
    tester.testTextInput.enterText('missing');
    await tester.pumpAndSettle();
    expect(find.text('No matching methods.').hitTestable(), findsOneWidget);
    tester.testTextInput.enterText('sort');
    await tester.pumpAndSettle();
    expect(find.text('sort_values').hitTestable(), findsOneWidget);
    expect(requests, hasLength(count));
    await key(LogicalKeyboardKey.tab);
    await key(LogicalKeyboardKey.enter);
    expect(requests, hasLength(count + 1));
    expect(requests.last, {
      'op': 'describe',
      'token': 'opaque0',
      'name': 'sort_values',
    });
  });

  testWidgets('sort and filter the live table projection', (tester) async {
    await start(tester);
    preview = {
      'kind': 'table',
      'text': 'Two cities',
      'columns': ['City', 'Count'],
      'rows': [
        ['Seattle', '2'],
        ['Portland', '4'],
      ],
    };
    await tap(tester, 'Run once');
    await tester.tap(find.byTooltip('Sort rows'));
    await tester.pumpAndSettle();
    await tap(tester, 'Count · Ascending');
    expect(requests.last, {
      'op': 'inspect',
      'token': 'opaque0',
      'offset': 0,
      'sort': 1,
      'descending': false,
    });
    await tap(tester, 'Filter and choose columns');
    await tester.enterText(find.byType(TextField).last, 'Portland');
    await tap(tester, 'Count');
    await tap(tester, 'Apply view');
    expect(requests.last, {
      'op': 'inspect',
      'token': 'opaque0',
      'offset': 0,
      'query': 'Portland',
      'columns': [0],
    });
  });
}
