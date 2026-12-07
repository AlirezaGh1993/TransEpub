package main

import (
	"archive/zip"
	"encoding/xml"
	"io"
	"path"
	"path/filepath"
	"strings"
)

type CoverResult struct {
	Success   bool   `json:"success"`
	CoverPath string `json:"cover_path"`
	Error     string `json:"error,omitempty"`
}

// FindEpubCover شناسایی مستقیم تصویر کاور از متادیتای OPF در باینری EPUB
func FindEpubCover(epubPath string) CoverResult {
	r, err := zip.OpenReader(epubPath)
	if err != nil {
		return CoverResult{Success: false, Error: err.Error()}
	}
	defer r.Close()

	var opfPath string
	for _, f := range r.File {
		if f.Name == "META-INF/container.xml" {
			rc, err := f.Open()
			if err == nil {
				data, _ := io.ReadAll(rc)
				rc.Close()
				opfPath = extractRootfile(data)
			}
			break
		}
	}

	if opfPath == "" {
		for _, f := range r.File {
			if strings.EqualFold(filepath.Ext(f.Name), ".opf") {
				opfPath = f.Name
				break
			}
		}
	}

	if opfPath == "" {
		return CoverResult{Success: false, Error: "فایل OPF یافت نشد"}
	}

	opfDir := path.Dir(opfPath)
	for _, f := range r.File {
		if f.Name == opfPath {
			rc, err := f.Open()
			if err == nil {
				data, _ := io.ReadAll(rc)
				rc.Close()
				coverRel := parseOpfForCover(data)
				if coverRel != "" {
					full := path.Clean(path.Join(opfDir, coverRel))
					return CoverResult{Success: true, CoverPath: full}
				}
			}
			break
		}
	}

	// روش جایگزین: جستجوی نام فایل دارای cover
	for _, f := range r.File {
		lower := strings.ToLower(f.Name)
		if (strings.HasSuffix(lower, ".jpg") || strings.HasSuffix(lower, ".jpeg") ||
			strings.HasSuffix(lower, ".png") || strings.HasSuffix(lower, ".webp")) &&
			strings.Contains(filepath.Base(lower), "cover") {
			return CoverResult{Success: true, CoverPath: f.Name}
		}
	}

	return CoverResult{Success: false, Error: "تصویر کاور پیدا نشد"}
}

func extractRootfile(data []byte) string {
	type Rootfile struct {
		FullPath string `xml:"full-path,attr"`
	}
	type Container struct {
		Rootfiles []Rootfile `xml:"rootfiles>rootfile"`
	}
	var c Container
	if xml.Unmarshal(data, &c) == nil && len(c.Rootfiles) > 0 {
		return c.Rootfiles[0].FullPath
	}
	return ""
}

func parseOpfForCover(data []byte) string {
	type Meta struct {
		Name    string `xml:"name,attr"`
		Content string `xml:"content,attr"`
	}
	type Item struct {
		ID         string `xml:"id,attr"`
		Href       string `xml:"href,attr"`
		Properties string `xml:"properties,attr"`
		MediaType  string `xml:"media-type,attr"`
	}
	type Package struct {
		Metadata []Meta `xml:"metadata>meta"`
		Items    []Item `xml:"manifest>item"`
	}

	var pkg Package
	if xml.Unmarshal(data, &pkg) != nil {
		return ""
	}

	coverID := ""
	for _, m := range pkg.Metadata {
		if strings.EqualFold(m.Name, "cover") {
			coverID = m.Content
			break
		}
	}

	for _, it := range pkg.Items {
		if strings.Contains(it.Properties, "cover-image") {
			return it.Href
		}
		if coverID != "" && it.ID == coverID {
			return it.Href
		}
	}

	for _, it := range pkg.Items {
		if strings.HasPrefix(it.MediaType, "image/") && strings.Contains(strings.ToLower(it.Href), "cover") {
			return it.Href
		}
	}

	return ""
}
