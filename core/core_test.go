package main

import (
	"strings"
	"testing"
)

func TestPrepareChapter(t *testing.T) {
	rawHTML := `<html><head><title>EP.2 تست عنوان</title></head><body>
		<div class="skiptranslate" translate="no">متن اول</div>
		<p>   &nbsp;  </p>
		<p><img src="../Images/img0006.webp"/></p>
	</body></html>`

	res := PrepareChapter(PrepareRequest{
		HTML:            rawHTML,
		EnableSplitting: false,
		MaxLimit:        25000,
	})

	if !res.Success {
		t.Fatal("PrepareChapter failed")
	}
	if res.Title != "EP.2 تست عنوان" {
		t.Fatalf("Expected title 'EP.2 تست عنوان', got '%s'", res.Title)
	}
	out := res.Segments[0]
	if strings.Contains(out, "skiptranslate") {
		t.Fatal("skiptranslate was not removed")
	}
	if !strings.Contains(out, "img0006.webp") {
		t.Fatal("Image tag was accidentally stripped")
	}
	if !strings.Contains(out, `id="injected-toc-header"`) {
		t.Fatal("Header h1 was not injected")
	}
}

func TestSplitChapterIntoSegments(t *testing.T) {
	p := "<p>" + strings.Repeat("سلام دنیا ", 100) + "</p>\n"
	bigHTML := strings.Repeat(p, 10)
	segments := SplitChapterIntoSegments(bigHTML, 2500)
	if len(segments) <= 1 {
		t.Fatalf("Expected multiple segments, got %d", len(segments))
	}
	for i, seg := range segments {
		if strings.Count(seg, "<p>") != strings.Count(seg, "</p>") {
			t.Fatalf("Segment %d has broken <p> tags", i)
		}
	}
}

func TestAuditLive(t *testing.T) {
	res := AuditLive(AuditLiveRequest{
		StartText:     "شروع ترجمه",
		EndText:       "پایان ترجمه",
		ExpectedStart: "Translate-Check-Start",
		ExpectedEnd:   "Translate-Check-End",
		HeaderText:    "فصل دوم: آزمایش",
		FullText:      "این یک متن فارسی تست است.",
		Blocks: []BlockInput{
			{Index: 0, Tag: "p", Text: "این یک پاراگراف ترجمه شده است."},
			{Index: 1, Tag: "p", Text: "This paragraph is completely untranslated English text."},
		},
	})

	if res.IsComplete {
		t.Fatal("AuditLive should fail when block 1 is untranslated")
	}
	if len(res.UntranslatedIndices) != 1 || res.UntranslatedIndices[0] != 1 {
		t.Fatalf("Expected untranslated index [1], got %v", res.UntranslatedIndices)
	}
}

func TestCleanForSave(t *testing.T) {
	dirty := `<div id="detector-start" class="sentinel-node notranslate-block">شروع</div>` +
		`<h1 id="injected-toc-header">📄 فصل سوم</h1>` +
		`<p><a href="#broken" data-original-href="ch2.xhtml">لینک</a></p>` +
		`<div id="detector-end" class="sentinel-node">پایان</div>`

	res := CleanForSave(CleanSaveRequest{HTML: dirty})
	if strings.Contains(res.CleanedHTML, "sentinel-node") {
		t.Fatal("Sentinel node was not removed")
	}
	if !strings.Contains(res.CleanedHTML, `href="ch2.xhtml"`) || strings.Contains(res.CleanedHTML, "data-original-href") {
		t.Fatal("Original href was not restored cleanly")
	}
	if res.ExtractedTitle != "فصل سوم" {
		t.Fatalf("Expected extracted title 'فصل سوم', got '%s'", res.ExtractedTitle)
	}
}