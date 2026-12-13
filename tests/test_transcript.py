import json
import sys

from lecture_slide import cli
from lecture_slide.transcript import align, speech_tokens


def recognized(*tokens):
    return [word for i, token in enumerate(tokens) for word in speech_tokens(token, i, i + 0.5)]


def test_alignment_preserves_original_text_and_leaves_missing_text_unaligned():
    source = '  This café demonstrates a nerve block.\r\n\r\nMissing words entirely.\r\n'
    words = recognized('this', 'café', 'demonstrates', 'a', 'serve', 'block')
    segments = align(source, words)
    spans = [(row['source_start_char'], row['source_end_char']) for row in segments]
    assert ''.join(source[start:end] for start, end in spans) == source
    assert spans[0][0] == 0
    assert all(a[1] == b[0] for a, b in zip(spans, spans[1:]))
    assert [row['alignment_status'] for row in segments] == ['aligned', 'unaligned']
    assert segments[0]['start_seconds'] == 0
    assert segments[0]['end_seconds'] == 5.5
    assert segments[1]['start_seconds'] is None


def test_passage_with_widely_separated_anchors_remains_unaligned():
    source = 'One two three four five six.'
    words = recognized('one', 'two', 'three', *(['aside'] * 12), 'four', 'five', 'six')
    assert align(source, words)[0]['alignment_status'] == 'unaligned'


def test_cli_writes_offsets_without_speech_recognition_text(tmp_path, monkeypatch):
    video = tmp_path / 'lecture.mp4'
    video.touch()
    source = tmp_path / 'lecture.txt'
    raw = b'This is the first slide.\r\n'
    source.write_bytes(raw)
    output = tmp_path / 'output'
    monkeypatch.setattr(cli, 'recognize',
                        lambda *args: recognized('this', 'is', 'the', 'first', 'slide'))
    monkeypatch.setattr(sys, 'argv', [
        'lecture-slide', 'align-transcript', '--video', str(video),
        '--transcript', str(source), '--output-dir', str(output), '--model-dir', 'test',
    ])
    cli.main()
    timeline = (output / 'transcript_timeline.json').read_text()
    assert 'first slide' not in timeline
    row, = json.loads(timeline)['transcript_segments']
    assert raw.decode()[row['source_start_char']:row['source_end_char']] == raw.decode()
    assert row['alignment_status'] == 'aligned'
