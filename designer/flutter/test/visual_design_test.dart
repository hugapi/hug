import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_design.dart';

const file = 'activities.py';
const create = '$file:create_activity',
    result = '$file:activities',
    exportKey = '$file:export_activity';

Data visualSource() => {
  'version': 1,
  'scope': file,
  'editable': true,
  'revision': 'reviewed',
  'layout': 'grid',
  'preference': 'inherit',
  'order': <int>[],
  'organization': {'hidden': <String>[], 'groups': <String, String>{}},
  'targets': [create, result, exportKey],
  'tools': {
    for (final (i, k) in [result, create, exportKey].indexed)
      k: {
        'name': k.split(':').last,
        'target': i,
        'title': ['Activities', 'Create activity', 'Export activity'][i],
        'button': 'Submit',
        'fields': [
          if (k != result)
            {
              'name': 'title',
              'label': 'Title',
              'control': 'text',
              'required': true,
              'type': 'str',
              'hint': '',
              'choices': <String>[],
            },
        ],
      },
  },
  'results': {
    result: {
      'columns': ['title', 'author', 'timestamp'],
    },
  },
  'design': {'blocks': <Data>[], 'results': <String, dynamic>{}},
};

void main() {
  test('Content above an automatic module keeps the tail inferred', () {
    final design = VisualDesign(visualSource());
    expect(design.preview.map((b) => b['target']), [create, result, exportKey]);
    final first = design.insert('heading');
    design.update({'id': first, 'kind': 'heading', 'text': 'F'});
    design.update({'id': first, 'kind': 'heading', 'text': 'Field notes'});
    design.insert('text', after: first);
    expect(design.blocks.map((b) => b['kind']), ['heading', 'text']);
    design.exclude(exportKey);
    final writer = design.visible[2]['id'];
    design.move(writer, 4);
    expect(design.preview.map((b) => b['target']), [
      null,
      null,
      result,
      create,
    ]);
    final change = design.proposal();
    expect(change['visual_revision'], 'reviewed');
    expect(change['organization']['hidden'], [exportKey]);
    expect(jsonEncode(change), isNot(contains('Example')));
    expect(jsonEncode(change), isNot(contains('fields')));
    for (var i = 0; i < 5; i++) {
      design.step(redo: false);
    }
    expect(design.dirty, isFalse);
    for (var i = 0; i < 5; i++) {
      design.step(redo: true);
    }
    expect(design.proposal(), change);
  });

  test('Move and exclude keep the view with its qualified source', () {
    final design = VisualDesign(visualSource());
    final reader = design.preview[1];
    final views = {
      'narrow': {'kind': 'cards', 'title': 'title'},
      'wide': {'kind': 'table'},
    };
    design.update({
      ...reader,
      'result': {'presentation': views},
    });
    design.move(reader['id'], 0);
    design.exclude(result);
    expect(design.preview.where((b) => b.containsKey('result')), isEmpty);
    design.exclude(result);
    expect(design.preview.first['result']['presentation'], views);
    design.update({
      ...reader,
      'result': {'presentation': <String, dynamic>{}},
    });
    expect(design.design['results'], isEmpty);
    design.step(redo: false);
    expect(design.design['results'][result], views);
    design.insert('spacer');
    expect(design.future, isEmpty);
  });

  test('Private or unsupported document revisions are never editable', () {
    expect(
      () => VisualDesign({...visualSource(), 'editable': false}),
      throwsFormatException,
    );
    expect(
      () => VisualDesign({...visualSource(), 'version': 2}),
      throwsFormatException,
    );
  });
}
