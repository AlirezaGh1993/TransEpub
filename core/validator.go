package main

import (
	"strings"
	"unicode"
)

type ValidationResult struct {
	Valid        bool    `json:"valid"`
	PersianChars int     `json:"persian_chars"`
	LatinChars   int     `json:"latin_chars"`
	CJKChars     int     `json:"cjk_chars"`
	ForeignChars int     `json:"foreign_chars"`
	PersianRatio float64 `json:"persian_ratio"`
	HasImages    bool    `json:"has_images"`
	Reason       string  `json:"reason,omitempty"`
}

// FastStripTags پاکسازی فوق‌سریع تگ‌های HTML بدون سربار Regex
func FastStripTags(content string) (string, bool) {
	var b strings.Builder
	b.Grow(len(content))
	inTag := false
	hasImages := false
	lower := strings.ToLower(content)

	if strings.Contains(lower, "<img") || strings.Contains(lower, "<image") || strings.Contains(lower, "<svg") {
		hasImages = true
	}

	for i := 0; i < len(content); i++ {
		c := content[i]
		if c == '<' {
			inTag = true
		} else if c == '>' {
			inTag = false
			b.WriteByte(' ')
		} else if !inTag {
			b.WriteByte(c)
		}
	}
	return b.String(), hasImages
}

// ValidateChapterText ارزیابی فوری کاراکترها بر مبنای Runeهای UTF-8 در حافظه رم
func ValidateChapterText(htmlContent string) ValidationResult {
	plainText, hasImages := FastStripTags(htmlContent)

	persianCount := 0
	latinCount := 0
	cjkCount := 0

	for _, r := range plainText {
		if (r >= 0x0600 && r <= 0x06FF) || (r >= 0xFB50 && r <= 0xFDFF) || (r >= 0xFE70 && r <= 0xFEFF) {
			persianCount++
		} else if (r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') {
			latinCount++
		} else if unicode.In(r, unicode.Hangul, unicode.Han, unicode.Hiragana, unicode.Katakana) ||
			(r >= 0xAC00 && r <= 0xD7AF) || (r >= 0x1100 && r <= 0x11FF) || (r >= 0x3130 && r <= 0x318F) {
			cjkCount++
		}
	}

	foreignTotal := latinCount + cjkCount
	totalMeaningful := persianCount + foreignTotal

	ratio := 0.0
	if totalMeaningful > 0 {
		ratio = float64(persianCount) / float64(totalMeaningful)
	}

	valid := true
	reason := ""

	// گیت امنیتی هوشمند: اگر متن چشمگیری به زبان خارجی باشد و درصد فارسی بسیار ناچیز باشد
	if foreignTotal > 80 && persianCount < 15 {
		if !(hasImages && foreignTotal < 220) {
			valid = false
			reason = "محتوای ارسالی فاقد متن ترجمه‌شده فارسی است."
		}
	}

	return ValidationResult{
		Valid:        valid,
		PersianChars: persianCount,
		LatinChars:   latinCount,
		CJKChars:     cjkCount,
		ForeignChars: foreignTotal,
		PersianRatio: ratio,
		HasImages:    hasImages,
		Reason:       reason,
	}
}