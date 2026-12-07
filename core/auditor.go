package main

import (
	"regexp"
	"strings"
	"unicode"
)

type BlockInput struct {
	Index int    `json:"index"`
	Tag   string `json:"tag"`
	Text  string `json:"text"`
}

type AuditLiveRequest struct {
	StartText     string       `json:"start_text"`
	EndText       string       `json:"end_text"`
	ExpectedStart string       `json:"expected_start"`
	ExpectedEnd   string       `json:"expected_end"`
	MidTexts      []string     `json:"mid_texts"`
	HeaderText    string       `json:"header_text"`
	FullText      string       `json:"full_text"`
	NudgeAttempts int          `json:"nudge_attempts"`
	Blocks        []BlockInput `json:"blocks"`
}

type AuditLiveResponse struct {
	IsComplete          bool   `json:"is_complete"`
	Reason              string `json:"reason,omitempty"`
	UntranslatedIndices []int  `json:"untranslated_indices"`
	NudgeHeader         bool   `json:"nudge_header"`
}

type CleanSaveRequest struct {
	HTML string `json:"html"`
}

type CleanSaveResponse struct {
	Success        bool   `json:"success"`
	CleanedHTML    string `json:"cleaned_html"`
	ExtractedTitle string `json:"extracted_title"`
}

var (
	reURL           = regexp.MustCompile(`(?i)https?://\S+|www\.\S+`)
	reEmail         = regexp.MustCompile(`[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}`)
	reISBN          = regexp.MustCompile(`(?i)isbn[:\s\-0-9xX]+`)
	reSentinelDiv   = regexp.MustCompile(`(?is)<div\b[^>]*class\s*=\s*["'][^"']*sentinel-node[^"']*["'][^>]*>.*?</div>`)
	reRestoreHref   = regexp.MustCompile(`(?i)<a\b([^>]*?)>`)
	reDataOrigHref  = regexp.MustCompile(`(?i)\s*data-original-href\s*=\s*(?:"([^"]*)"|'([^']*)')`)
	reAttrHref      = regexp.MustCompile(`(?i)\bhref\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)`)
	reHeaderExtract = regexp.MustCompile(`(?is)<(?:h1|h2|h3|div)\b[^>]*(?:id\s*=\s*["']injected-toc-header["']|data-toc-header)[^>]*>(.*?)</(?:h1|h2|h3|div)>`)
	reAnyH123       = regexp.MustCompile(`(?is)<h[123]\b[^>]*>(.*?)</h[123]>`)
)

func countRunes(text string) (persian, latin, cjk int) {
	for _, r := range text {
		if (r >= 0x0600 && r <= 0x06FF) || (r >= 0xFB50 && r <= 0xFDFF) || (r >= 0xFE70 && r <= 0xFEFF) {
			persian++
		} else if (r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') {
			latin++
		} else if unicode.In(r, unicode.Hangul, unicode.Han, unicode.Hiragana, unicode.Katakana) ||
			(r >= 0xAC00 && r <= 0xD7AF) || (r >= 0x1100 && r <= 0x11FF) || (r >= 0x3130 && r <= 0x318F) {
			cjk++
		}
	}
	return
}

func isBlockTextUntranslated(rawText string) bool {
	text := strings.TrimSpace(rawText)
	if len([]rune(text)) < 5 {
		return false
	}

	text = reURL.ReplaceAllString(text, "")
	text = reEmail.ReplaceAllString(text, "")
	text = reISBN.ReplaceAllString(text, "")
	text = strings.TrimSpace(text)

	if len([]rune(text)) < 4 {
		return false
	}

	pCount, lCount, cCount := countRunes(text)
	foreignCount := lCount + cCount

	if foreignCount < 6 {
		return false
	}
	if pCount > 0 && (float64(pCount)/float64(pCount+foreignCount)) >= 0.18 {
		return false
	}
	if foreignCount >= 6 && pCount == 0 {
		return true
	}
	if foreignCount >= 20 && (float64(pCount)/float64(pCount+foreignCount)) < 0.15 {
		return true
	}
	return false
}

// AuditLive ممیزی بلادرنگ سنتینل‌ها، هدر و تک‌تک پاراگراف‌ها در Go
func AuditLive(req AuditLiveRequest) AuditLiveResponse {
	startT := strings.TrimSpace(req.StartText)
	pStart, _, _ := countRunes(startT)
	if startT == "" || startT == req.ExpectedStart || pStart == 0 {
		return AuditLiveResponse{IsComplete: false, Reason: "سنتینل آغازین هنوز ترجمه نشده است"}
	}

	endT := strings.TrimSpace(req.EndText)
	pEnd, _, _ := countRunes(endT)
	if endT == "" || endT == req.ExpectedEnd || pEnd == 0 {
		return AuditLiveResponse{IsComplete: false, Reason: "سنتینل پایانی هنوز ترجمه نشده است"}
	}

	for _, mid := range req.MidTexts {
		mT := strings.TrimSpace(mid)
		pMid, _, _ := countRunes(mT)
		if strings.HasPrefix(mT, "Translate-Check-Mid") || pMid == 0 {
			return AuditLiveResponse{IsComplete: false, Reason: "نقاط میانی هنوز به طور کامل پردازش نشده‌اند"}
		}
	}

	if hT := strings.TrimSpace(req.HeaderText); hT != "" {
		pH, _, cH := countRunes(hT)
		if cH > 0 && pH == 0 {
			return AuditLiveResponse{
				IsComplete:  false,
				Reason:      "عنوان فصل هنوز در حال ترجمه است",
				NudgeHeader: true,
			}
		}
	}

	var untranslatedIndices []int
	for _, b := range req.Blocks {
		if isBlockTextUntranslated(b.Text) {
			untranslatedIndices = append(untranslatedIndices, b.Index)
		}
	}

	if len(untranslatedIndices) > 0 {
		totalP, totalL, _ := countRunes(req.FullText)
		isDominantlyPersian := totalP > 50 && float64(totalP) > (float64(totalL)*0.75)
		totalBlocks := len(req.Blocks)
		if totalBlocks < 1 {
			totalBlocks = 1
		}
		isMinority := (float64(len(untranslatedIndices)) / float64(totalBlocks)) <= 0.12

		if req.NudgeAttempts >= 3 && isDominantlyPersian && isMinority {
			return AuditLiveResponse{IsComplete: true, UntranslatedIndices: []int{}}
		}

		return AuditLiveResponse{
			IsComplete:          false,
			Reason:              "بخش‌های ترجمه‌نشده شناسایی شد",
			UntranslatedIndices: untranslatedIndices,
		}
	}

	return AuditLiveResponse{IsComplete: true, UntranslatedIndices: []int{}}
}

// CleanForSave پاکسازی سنتینل‌ها، بازیابی لینک‌ها و استخراج عنوان نهایی برای ذخیره
func CleanForSave(req CleanSaveRequest) CleanSaveResponse {
	cleaned := reSentinelDiv.ReplaceAllString(req.HTML, "")

	// بازیابی لینک‌های اصلی
	cleaned = reRestoreHref.ReplaceAllStringFunc(cleaned, func(aTag string) string {
		m := reDataOrigHref.FindStringSubmatch(aTag)
		if len(m) < 3 {
			return aTag
		}
		origHref := m[1]
		if origHref == "" {
			origHref = m[2]
		}
		withoutOrig := reDataOrigHref.ReplaceAllString(aTag, "")
		if reAttrHref.MatchString(withoutOrig) {
			return reAttrHref.ReplaceAllString(withoutOrig, `href="`+origHref+`"`)
		}
		return strings.TrimSuffix(withoutOrig, ">") + ` href="` + origHref + `">`
	})

	// استخراج عنوان ترجمه‌شده
	rawTitle := ""
	if m := reHeaderExtract.FindStringSubmatch(cleaned); len(m) > 1 {
		rawTitle, _ = FastStripTags(m[1])
	} else if m := reAnyH123.FindStringSubmatch(cleaned); len(m) > 1 {
		rawTitle, _ = FastStripTags(m[1])
	}

	rawTitle = strings.TrimSpace(rawTitle)
	rawTitle = strings.TrimLeft(rawTitle, "📄 \t\r\n")
	rawTitle = strings.TrimSpace(rawTitle)

	runes := []rune(rawTitle)
	if len(runes) > 200 {
		rawTitle = string(runes[:200])
	}

	return CleanSaveResponse{
		Success:        true,
		CleanedHTML:    cleaned,
		ExtractedTitle: rawTitle,
	}
}