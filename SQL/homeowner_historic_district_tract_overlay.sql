WITH ListedDistricts AS
(
    SELECT
        d.USNId,
        d.USNNum,
        d.USNName,
        d.EligibilityDesc,
        d.Shape,
        d.Shape.STArea() AS DistrictArea
    FROM CRISGIS.dbo.ViewUSNDistrictBldgPoly d
    WHERE d.EligibilityDesc = 'Listed'
),
Tracts AS
(
    SELECT
        t.ObjectID,
        t.Tract_Name,
        t.City_Name,
        t.Shape
        -- add tract status/change fields here if needed
        -- , t.CurrentStatus
        -- , t.PreviousStatus
        -- , t.StatusChange
    FROM CRISGIS.dbo.QUALIFYINGCENSUSTRACTS_HOME t
)
SELECT
    t.ObjectID,
    t.Tract_Name,
    t.City_Name,

    d.USNId,
    d.USNNum,
    d.USNName,
    d.EligibilityDesc,

    i.IntersectionArea,
    d.DistrictArea,

    CASE
        WHEN d.DistrictArea > 0
            THEN (i.IntersectionArea / d.DistrictArea)
        ELSE NULL
    END AS FractionDistrictInTract

FROM Tracts t
LEFT JOIN ListedDistricts d
    ON d.Shape.STIntersects(t.Shape) = 1
OUTER APPLY
(
    SELECT 
		CASE
			WHEN d.Shape IS NOT NULL
			THEN d.Shape.STIntersection(t.Shape).STArea() 
			ELSE NULL
		END AS IntersectionArea

) i
WHERE d.USNId IS NULL or i.IntersectionArea > 0
ORDER BY
    t.Tract_Name,
    d.USNName;

    