package main

import (
	"html"
	"regexp"
	"strings"
)

type PrepareRequest struct {
	HTML            string `json:"html"`
	ChapterTitle    string `json:"chapter_title"`
	EnableSplitting bool   `json:"enable_splitting"`
	MaxLimit        int    `json:"max_limit"`
}

type PrepareResponse struct {
	Success  bool     `json:"success"`
	Title    string   `json:"title"`
	Segments []string `json:"segments"`
}

type SplitRequest struct {
	HTML     string `json:"html"`
	MaxLimit int    `json:"max_limit"`
}

type SplitResponse struct {
	Success  bool     `json:"success"`
	Segments []string `json:"segments"`
}

var (
	reTitleTag       = regexp.MustCompile(`(?is)<title[^>]*>(.*?)</title>`)
	reBodyTag        = regexp.MustCompile(`(?is)<body[^>]*>(.*?)</body>`)
	reHasHeading     = regexp.MustCompile(`(?i)<h[12][\s>]`)
	reBlockedAttrs   = regexp.MustCompile(`(?i)\s+(?:translate|data-translate|data-i18n|data-google-container|data-lib-translated)\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)`)
	reClassAttr      = regexp.MustCompile(`(?i)\bclass\s*=\s*(?:"([^"]*)"|'([^']*)')`)
	reAnchorHref     = regexp.MustCompile(`(?i)<a\b([^>]*?)\bhref\s*=\s*(?:"([^"]*)"|'([^']*)')([^>]*)>`)
	reEmptyBlockTag  = regexp.MustCompile(`(?is)<(p|div|span|li|blockquote|section|article|h[1-6])\b[^>]*>([\s\x{00a0}\x{200b}\x{200c}\x{200d}\x{200e}\x{200f}\x{2060}\x{feff}]|&nbsp;)*</(p|div|span|li|blockquote|section|article|h[1-6])>`)
	reKeepMediaTags  = regexp.MustCompile(`(?i)<(?:img|image|svg|canvas|iframe|embed|video|audio|table|input|button|textarea|hr)\b`)
	blockedClassList = map[string]bool{
		"skiptranslate":        true,
		"notranslate":          true,
		"goog-te-menu":         true,
		"goog-te-banner-frame": true,
		"translated-ltr":       true,
	}
	voidTags = map[string]bool{
		"area": true, "base": true, "br": true, "col": true, "embed": true,
		"hr": true, "img": true, "image": true, "input": true, "link": true,
		"meta": true, "param": true, "source": true, "track": true, "wbr": true,
	}
)

// RemoveTranslationBlockers حذف کلاس‌ها و صفات مزاحم مترجم گوگل
func RemoveTranslationBlockers(rawHTML string) string {
	cleaned := reBlockedAttrs.ReplaceAllString(rawHTML, "")
	cleaned = reClassAttr.ReplaceAllStringFunc(cleaned, func(match string) string {
		sub := reClassAttr.FindStringSubmatch(match)
		if len(sub) < 3 {
			return match
		}
		quote := `"`
		val := sub[1]
		if val == "" && sub[2] != "" {
			val = sub[2]
			quote = `'`
		}
		parts := strings.Fields(val)
		var kept []string
		for _, p := range parts {
			if !blockedClassList[strings.ToLower(p)] {
				kept = append(kept, p)
			}
		}
		if len(kept) == 0 {
			return ""
		}
		return "class=" + quote + strings.Join(kept, " ") + quote
	})
	return cleaned
}

// PreserveAnchorHrefs ذخیره آدرس اصلی لینک‌ها در data-original-href
func PreserveAnchorHrefs(rawHTML string) string {
	return reAnchorHref.ReplaceAllStringFunc(rawHTML, func(tag string) string {
		if strings.Contains(strings.ToLower(tag), "data-original-href") {
			return tag
		}
		sub := reAnchorHref.FindStringSubmatch(tag)
		if len(sub) < 5 {
			return tag
		}
		href := sub[2]
		if href == "" {
			href = sub[3]
		}
		if href == "" {
			return tag
		}
		return strings.TrimSuffix(tag, ">") + ` data-original-href="` + html.EscapeString(href) + `">`
	})
}

// RemoveEmptyBlocks حذف تکرارشونده بلوک‌های خالی فاقد تصویر یا المان رسانه‌ای
func RemoveEmptyBlocks(rawHTML string) string {
	curr := rawHTML
	for pass := 0; pass < 4; pass++ {
		next := reEmptyBlockTag.ReplaceAllStringFunc(curr, func(block string) string {
			if reKeepMediaTags.MatchString(block) {
				return block
			}
			// تطبیق نام تگ باز و بسته
			return ""
		})
		if next == curr {
			break
		}
		curr = next
	}
	return curr
}

// extractTopLevelNodes تفکیک بلوک‌های سطح بالا بدون بریدن وسط تگ‌های تو در تو
func extractTopLevelNodes(s string) []string {
	var nodes []string
	n := len(s)
	i := 0
	depth := 0
	start := 0

	for i < n {
		if s[i] == '<' {
			// اگر در سطح صفر هستیم و قبل از این تگ متن خام داشتیم، آن را ثبت کن
			if depth == 0 && i > start {
				txt := strings.TrimSpace(s[start:i])
				if txt != "" {
					nodes = append(nodes, s[start:i])
				}
				start = i
			}

			// پیدا کردن انتهای تگ فعلی با رعایت کوتیشن‌ها
			j := i + 1
			inQuote := byte(0)
			for j < n {
				ch := s[j]
				if inQuote != 0 {
					if ch == inQuote {
						inQuote = 0
					}
				} else {
					if ch == '"' || ch == '\'' {
						inQuote = ch
					} else if ch == '>' {
						break
					}
				}
				j++
			}
			if j >= n {
				break
			}

			tagContent := strings.TrimSpace(s[i+1 : j])
			if strings.HasPrefix(tagContent, "!--") || strings.HasPrefix(tagContent, "!") || strings.HasPrefix(tagContent, "?") {
				// کامنت یا دکلریشن
				if depth == 0 {
					nodes = append(nodes, s[start:j+1])
					start = j + 1
				}
				i = j + 1
				continue
			}

			isClosing := strings.HasPrefix(tagContent, "/")
			isSelfClosing := strings.HasSuffix(tagContent, "/")

			// استخراج نام تگ
			nameStr := tagContent
			if isClosing {
				nameStr = strings.TrimSpace(nameStr[1:])
			}
			if isSelfClosing && len(nameStr) > 0 {
				nameStr = strings.TrimSpace(nameStr[:len(nameStr)-1])
			}
			spaceIdx := strings.IndexAny(nameStr, " \t\r\n/")
			tagName := nameStr
			if spaceIdx != -1 {
				tagName = nameStr[:spaceIdx]
			}
			tagName = strings.ToLower(tagName)

			if isClosing {
				if depth > 0 {
					depth--
				}
				if depth == 0 {
					nodes = append(nodes, s[start:j+1])
					start = j + 1
				}
			} else if isSelfClosing || voidTags[tagName] {
				if depth == 0 {
					nodes = append(nodes, s[start:j+1])
					start = j + 1
				}
			} else {
				depth++
			}

			i = j + 1
		} else {
			i++
		}
	}

	if start < n {
		rem := strings.TrimSpace(s[start:])
		if rem != "" {
			nodes = append(nodes, s[start:])
		}
	}
	return nodes
}

func collectSplittableBlocks(rawHTML string, maxLimit int, blocks *[]string) {
	nodes := extractTopLevelNodes(rawHTML)
	for _, node := range nodes {
		if len(node) <= maxLimit {
			*blocks = append(*blocks, node)
			continue
		}

		trimmed := strings.TrimSpace(node)
		if strings.HasPrefix(trimmed, "<") {
			firstClose := strings.IndexByte(trimmed, '>')
			lastOpen := strings.LastIndex(trimmed, "</")
			if firstClose != -1 && lastOpen > firstClose {
				inner := trimmed[firstClose+1 : lastOpen]
				tagHead := trimmed[1:firstClose]
				// [اصلاح‌شده]: تگ والد هنگام تقسیم بازگشتی حفظ می‌شود تا ساختار HTML خراب نشود
				if strings.Contains(inner, "<") {
					var innerBlocks []string
					collectSplittableBlocks(inner, maxLimit, &innerBlocks)
					openTag := "<" + tagHead + ">"
					closeTag := "</" + strings.Fields(tagHead)[0] + ">"
					for _, b := range innerBlocks {
						*blocks = append(*blocks, openTag+b+closeTag)
					}
					continue
				}
				// برگ متنی بزرگ: شکستن بر اساس کلمات
				tagName := strings.Fields(tagHead)[0]
				chunkLimit := maxLimit / 2
				if chunkLimit < 1000 {
					chunkLimit = 1000
				}
				words := strings.Fields(inner)
				var chunk strings.Builder
				for _, w := range words {
					if chunk.Len()+len(w)+1 > chunkLimit && chunk.Len() > 0 {
						*blocks = append(*blocks, "<"+tagName+">"+chunk.String()+"</"+tagName+">")
						chunk.Reset()
					}
					if chunk.Len() > 0 {
						chunk.WriteByte(' ')
					}
					chunk.WriteString(w)
				}
				if chunk.Len() > 0 {
					*blocks = append(*blocks, "<"+tagName+">"+chunk.String()+"</"+tagName+">")
				}
				continue
			}
		}
		*blocks = append(*blocks, node)
	}
}

// SplitChapterIntoSegments تقسیم فصل به سگمنت‌های متعادل با سقف کاراکتر مشخص
func SplitChapterIntoSegments(htmlContent string, maxLimit int) []string {
	if maxLimit <= 0 {
		maxLimit = 25000
	}
	if len(htmlContent) <= maxLimit {
		return []string{htmlContent}
	}

	var blocks []string
	collectSplittableBlocks(htmlContent, maxLimit, &blocks)

	var segments []string
	var curr strings.Builder

	for _, b := range blocks {
		if curr.Len()+len(b) > maxLimit && curr.Len() > 0 {
			segments = append(segments, curr.String())
			curr.Reset()
		}
		if curr.Len() > 0 {
			curr.WriteByte('\n')
		}
		curr.WriteString(b)
	}
	if curr.Len() > 0 {
		segments = append(segments, curr.String())
	}
	if len(segments) == 0 {
		return []string{htmlContent}
	}
	return segments
}

// PrepareChapter آماده‌سازی کامل فصل در Go (تمیزکاری، عنوان، لینک‌ها و قطعه‌بندی)
func PrepareChapter(req PrepareRequest) PrepareResponse {
	title := strings.TrimSpace(req.ChapterTitle)
	if title == "" {
		if m := reTitleTag.FindStringSubmatch(req.HTML); len(m) > 1 {
			cand := strings.TrimSpace(html.UnescapeString(m[1]))
			lowerCand := strings.ToLower(cand)
			if cand != "" && lowerCand != "untitled" && lowerCand != "chapter" {
				title = cand
			}
		}
	}

	bodyContent := req.HTML
	if m := reBodyTag.FindStringSubmatch(req.HTML); len(m) > 1 {
		bodyContent = m[1]
	}

	bodyContent = RemoveTranslationBlockers(bodyContent)
	cleaned := RemoveEmptyBlocks(bodyContent)
	if strings.TrimSpace(cleaned) != "" {
		bodyContent = cleaned
	}
	bodyContent = PreserveAnchorHrefs(bodyContent)

	if title != "" && !reHasHeading.MatchString(bodyContent) {
		bodyContent = `<h1 id="injected-toc-header" data-toc-header="true" class="injected-toc-header">` +
			html.EscapeString(title) + `</h1>` + bodyContent
	}

	maxLimit := req.MaxLimit
	if maxLimit <= 0 {
		maxLimit = 25000
	}

	var segments []string
	if req.EnableSplitting && len(bodyContent) > maxLimit {
		segments = SplitChapterIntoSegments(bodyContent, maxLimit)
	} else {
		segments = []string{bodyContent}
	}

	return PrepareResponse{
		Success:  true,
		Title:    title,
		Segments: segments,
	}
}