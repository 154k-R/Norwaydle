


async function test() {

    const municipality_pictures = document.querySelectorAll(".municipality-picture")

    let i = 0;
    municipality_pictures.forEach(image => {
        GetDailyImage(image, i);
        i++;
    });












    const counties = await fetch("/static/fylker.json").then(r => r.json());
    const municipalities = await fetch("/static/kommuner.json").then(r => r.json());

    const map_container = document.querySelector("#map-container");

    counties.counties.forEach(county => {
        const newElement = document.createElementNS(
            "http://www.w3.org/2000/svg",
            "path"
        );

        newElement.setAttribute("d", county.path);
        newElement.setAttribute("id", county.id);
        newElement.classList.add("county");

        map_container.appendChild(newElement);

        newElement.addEventListener("click", ()=> countiesOnClick(newElement, county))
        newElement.addEventListener("mouseenter", () => { newElement.classList.add("county-hover"); });
        newElement.addEventListener("mouseleave", () => { newElement.classList.remove("county-hover") });
    });
}


function countiesOnClick(element, county) {
    console.log(`Clicked ${county.name}!`)
}




async function GetDailyImage(imageElement, i) {
    const response = await fetch(`/daily/${i}`, {method: "GET"})

    if (!response.ok) {
        alert("Could not load Street View");
        return;
    }

    const imageBlob = await response.blob();
    const imageUrl = URL.createObjectURL(imageBlob);

    // Release the previous temporary image URL.
    if (imageElement.dataset.objectUrl) {
        URL.revokeObjectURL(imageElement.dataset.objectUrl);
    }

    imageElement.src = imageUrl;
    imageElement.dataset.objectUrl = imageUrl;
}




test();
